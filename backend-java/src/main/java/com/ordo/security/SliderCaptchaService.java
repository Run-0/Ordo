package com.ordo.security;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import com.ordo.guard.RedisRateLimiter;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.Base64;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

@Service
public class SliderCaptchaService {

    public static final int STAGE_W = 310;
    public static final int STAGE_H = 156;
    public static final int TILE_SIZE = 60;
    public static final int PIECE_SIZE = 44;
    public static final int PAD_X = 4;
    public static final int PAD_Y = 12;
    public static final int TOLERANCE_PX = 6;
    public static final int MAX_ATTEMPTS = 3;
    public static final long CHALLENGE_TTL_SECONDS = 120;
    public static final long TOKEN_TTL_SECONDS = 180;

    private static final String CHALLENGE_PREFIX = "captcha:challenge:";
    private static final String TOKEN_PREFIX = "captcha:token:";

    private static final String[][] PALETTES = {
            {"#dbeafe", "#e0e7ff", "#fce7f3", "#60a5fa", "#818cf8", "#f472b6"},
            {"#d1fae5", "#e0f2fe", "#ede9fe", "#34d399", "#38bdf8", "#a78bfa"},
            {"#fef3c7", "#ffedd5", "#fce7f3", "#fbbf24", "#fb923c", "#f472b6"},
            {"#e0f2fe", "#cffafe", "#f3e8ff", "#0ea5e9", "#06b6d4", "#a855f7"},
            {"#e2e8f0", "#dbeafe", "#fae8ff", "#64748b", "#3b82f6", "#c084fc"}
    };

    private final StringRedisTemplate redisTemplate;
    private final RedisRateLimiter rateLimiter;
    private final byte[] hmacKey;
    private final SecureRandom secureRandom = new SecureRandom();

    public SliderCaptchaService(
            StringRedisTemplate redisTemplate,
            RedisRateLimiter rateLimiter,
            OrdoProperties properties
    ) {
        this.redisTemplate = redisTemplate;
        this.rateLimiter = rateLimiter;
        this.hmacKey = properties.auth().emailOtpSecret().getBytes(StandardCharsets.UTF_8);
    }

    public Map<String, Object> createChallenge(String ip) {
        rateLimiter.consumeWindow("captcha-create-ip", ip, 40, 60_000, "获取安全验证过于频繁，请稍后再试");

        String challengeId = UUID.randomUUID().toString();
        int targetX = randomInt(98, 234);
        int targetY = randomInt(20, 82);
        SvgPair svgs = renderCaptchaSvgs(targetX, targetY);

        String key = CHALLENGE_PREFIX + challengeId;
        Map<String, String> hash = new LinkedHashMap<>();
        hash.put("targetX", String.valueOf(targetX));
        hash.put("targetY", String.valueOf(targetY));
        hash.put("attempts", "0");
        hash.put("ipHash", hashIp(ip));
        redisTemplate.opsForHash().putAll(key, hash);
        redisTemplate.expire(key, Duration.ofSeconds(CHALLENGE_TTL_SECONDS));

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("challengeId", challengeId);
        result.put("bgImage", svgs.bgImage());
        result.put("pieceImage", svgs.pieceImage());
        result.put("y", targetY);
        result.put("width", STAGE_W);
        result.put("height", STAGE_H);
        result.put("tileSize", TILE_SIZE);
        result.put("maxOffset", STAGE_W - TILE_SIZE);
        return result;
    }

    public Map<String, Object> verifyChallenge(String ip, String challengeId, Double offsetX, Double durationMs, List<List<Double>> trail) {
        rateLimiter.consumeWindow("captcha-verify-ip", ip, 45, 60_000, "安全验证尝试过于频繁，请稍后再试");

        if (challengeId == null || challengeId.isBlank() || offsetX == null || durationMs == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "人机验证参数无效。");
        }

        String key = CHALLENGE_PREFIX + challengeId.trim();
        Map<Object, Object> entry = redisTemplate.opsForHash().entries(key);
        if (entry == null || entry.isEmpty() || !hashIp(ip).equals(String.valueOf(entry.get("ipHash")))) {
            redisTemplate.delete(key);
            throw new ApiException(HttpStatus.BAD_REQUEST, "验证已过期，请刷新拼图重试。", "CAPTCHA_EXPIRED");
        }

        int targetX = Integer.parseInt(String.valueOf(entry.get("targetX")));
        boolean posOk = Double.isFinite(offsetX) && Math.abs(offsetX - targetX) <= TOLERANCE_PX;
        boolean humanOk = validateHumanTrail(trail, offsetX, durationMs);

        if (!posOk || !humanOk) {
            Long attempts = redisTemplate.opsForHash().increment(key, "attempts", 1);
            boolean exhausted = attempts != null && attempts >= MAX_ATTEMPTS;
            if (exhausted) {
                redisTemplate.delete(key);
            }
            throw new ApiException(
                    HttpStatus.BAD_REQUEST,
                    exhausted ? "多次未对齐，已刷新拼图。" : "未对齐缺口，请重试。",
                    exhausted ? "CAPTCHA_REFRESH" : "CAPTCHA_MISMATCH"
            );
        }

        redisTemplate.delete(key);
        byte[] rawId = new byte[18];
        secureRandom.nextBytes(rawId);
        String tokenId = Base64.getUrlEncoder().withoutPadding().encodeToString(rawId);
        String sig = signTokenId(tokenId, ip);
        redisTemplate.opsForValue().set(TOKEN_PREFIX + tokenId, hashIp(ip), Duration.ofSeconds(TOKEN_TTL_SECONDS));

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("ok", true);
        result.put("captchaToken", tokenId + "." + sig);
        return result;
    }

    public void consumeToken(String ip, String rawToken) {
        if (rawToken == null || !rawToken.contains(".")) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请先完成人机验证后再发送验证码。");
        }
        String[] parts = rawToken.trim().split("\\.", 2);
        if (parts.length != 2 || parts[0].isBlank() || parts[1].isBlank()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "人机验证凭证无效，请重新验证。");
        }
        String tokenId = parts[0];
        String sig = parts[1];
        String key = TOKEN_PREFIX + tokenId;

        String storedIpHash = redisTemplate.opsForValue().getAndDelete(key);
        if (storedIpHash == null || !storedIpHash.equals(hashIp(ip))) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "人机验证已过期或已使用，请重新验证。");
        }

        String expectedSig = signTokenId(tokenId, ip);
        if (!MessageDigest.isEqual(
                sig.getBytes(StandardCharsets.UTF_8),
                expectedSig.getBytes(StandardCharsets.UTF_8)
        )) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "人机验证凭证校验失败，请重新验证。");
        }
    }

    public Map<String, Object> peekChallengeTarget(String challengeId) {
        if (challengeId == null || challengeId.isBlank()) {
            return null;
        }
        Map<Object, Object> entry = redisTemplate.opsForHash().entries(CHALLENGE_PREFIX + challengeId.trim());
        if (entry == null || entry.isEmpty()) {
            return null;
        }
        Map<String, Object> target = new LinkedHashMap<>();
        target.put("targetX", Integer.parseInt(String.valueOf(entry.get("targetX"))));
        target.put("targetY", Integer.parseInt(String.valueOf(entry.get("targetY"))));
        return target;
    }

    static boolean validateHumanTrail(List<List<Double>> trail, double offsetX, double durationMs) {
        if (!Double.isFinite(durationMs) || durationMs < 180 || durationMs > 25_000) {
            return false;
        }
        if (trail == null || trail.size() < 5 || trail.size() > 400) {
            return false;
        }
        Set<Long> distinctX = new HashSet<>();
        double prevT = Double.NEGATIVE_INFINITY;
        Double firstX = null;
        Double lastX = null;
        Double firstT = null;
        Double lastT = null;

        for (List<Double> pt : trail) {
            if (pt == null || pt.size() < 3) return false;
            Double x = pt.get(0);
            Double y = pt.get(1);
            Double t = pt.get(2);
            if (x == null || y == null || t == null
                    || !Double.isFinite(x) || !Double.isFinite(y) || !Double.isFinite(t)) {
                return false;
            }
            if (t < prevT) return false;
            prevT = t;
            if (firstX == null) {
                firstX = x;
                firstT = t;
            }
            lastX = x;
            lastT = t;
            distinctX.add(Math.round(x));
        }

        if (distinctX.size() < 4) return false;
        if (firstX > 28) return false;
        if (Math.abs(lastX - offsetX) > 14) return false;
        return (lastT - firstT) >= 120;
    }

    private SvgPair renderCaptchaSvgs(int targetX, int targetY) {
        int paletteIdx = randomInt(0, PALETTES.length);
        int waveShift = randomInt(-14, 15);
        int orb1X = randomInt(32, 110);
        int orb1Y = randomInt(22, 84);
        int orb2X = randomInt(140, 260);
        int orb2Y = randomInt(26, 98);
        int orb3X = randomInt(90, 220);
        int orb3Y = randomInt(92, 148);
        int cardX = randomInt(20, 226);
        int cardY = randomInt(18, 96);
        int dotX = randomInt(38, 270);
        int dotY = randomInt(24, 128);
        int triX = randomInt(44, 264);
        int triY = randomInt(22, 96);

        int vbShiftX = randomInt(10, 90);
        int vbShiftY = randomInt(10, 60);
        String slotPath = buildJigsawPath(targetX + PAD_X + vbShiftX, targetY + PAD_Y + vbShiftY);
        int decoyX = targetX > 170 ? randomInt(36, 88) : randomInt(212, 250);
        int decoyY = randomInt(22, 92);
        String decoyPath = buildJigsawPath(decoyX + PAD_X + vbShiftX, decoyY + PAD_Y + vbShiftY);

        String artwork = buildArtworkLayer(
                paletteIdx, waveShift, orb1X, orb1Y, orb2X, orb2Y, orb3X, orb3Y,
                cardX, cardY, dotX, dotY, triX, triY
        );

        String bgSvg = "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"" + STAGE_W + "\" height=\"" + STAGE_H
                + "\" viewBox=\"" + vbShiftX + " " + vbShiftY + " " + STAGE_W + " " + STAGE_H + "\">"
                + "<g transform=\"translate(" + vbShiftX + "," + vbShiftY + ")\">" + artwork + "</g>"
                + "<path d=\"" + decoyPath + "\" fill=\"rgba(255,255,255,0.16)\" stroke=\"rgba(255,255,255,0.28)\" stroke-width=\"1\"/>"
                + "<path d=\"" + slotPath + "\" fill=\"rgba(15,23,42,0.42)\" stroke=\"rgba(255,255,255,0.82)\" stroke-width=\"1.4\"/>"
                + "</svg>";

        String piecePath = buildJigsawPath(PAD_X, PAD_Y);
        String pieceSvg = "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"" + TILE_SIZE + "\" height=\"" + TILE_SIZE
                + "\" viewBox=\"0 0 " + TILE_SIZE + " " + TILE_SIZE + "\">"
                + "<defs>"
                + "<clipPath id=\"piece-clip\"><path d=\"" + piecePath + "\"/></clipPath>"
                + "<filter id=\"piece-glow\" x=\"-15%\" y=\"-15%\" width=\"130%\" height=\"130%\">"
                + "<feDropShadow dx=\"0\" dy=\"2\" stdDeviation=\"2.2\" flood-color=\"#0f172a\" flood-opacity=\"0.34\"/>"
                + "</filter>"
                + "</defs>"
                + "<g filter=\"url(#piece-glow)\">"
                + "<g clip-path=\"url(#piece-clip)\">"
                + "<g transform=\"translate(" + (-targetX) + "," + (-targetY) + ")\">" + artwork + "</g>"
                + "</g>"
                + "<path d=\"" + piecePath + "\" fill=\"none\" stroke=\"rgba(255,255,255,0.95)\" stroke-width=\"1.8\"/>"
                + "</g>"
                + "</svg>";

        return new SvgPair(toSvgDataUri(bgSvg), toSvgDataUri(pieceSvg));
    }

    private static String buildJigsawPath(int x, int y) {
        int s = PIECE_SIZE;
        int r = 8;
        int h = s / 2;
        return "M " + x + " " + y
                + " L " + (x + h - r) + " " + y
                + " A " + r + " " + r + " 0 1 1 " + (x + h + r) + " " + y
                + " L " + (x + s) + " " + y
                + " L " + (x + s) + " " + (y + h - r)
                + " A " + r + " " + r + " 0 1 1 " + (x + s) + " " + (y + h + r)
                + " L " + (x + s) + " " + (y + s)
                + " L " + x + " " + (y + s)
                + " L " + x + " " + (y + h + r)
                + " A " + r + " " + r + " 0 1 0 " + x + " " + (y + h - r)
                + " Z";
    }

    private static String buildArtworkLayer(
            int paletteIdx, int waveShift,
            int orb1X, int orb1Y, int orb2X, int orb2Y, int orb3X, int orb3Y,
            int cardX, int cardY, int dotX, int dotY, int triX, int triY
    ) {
        String[] p = PALETTES[paletteIdx];
        int waveY1 = 92 + waveShift;
        int waveY2 = 114 - Math.round(waveShift / 2.0f);
        StringBuilder grid = new StringBuilder();
        for (int gx = 28; gx < STAGE_W; gx += 32) {
            grid.append("<line x1=\"").append(gx).append("\" y1=\"0\" x2=\"").append(gx)
                    .append("\" y2=\"").append(STAGE_H).append("\" stroke=\"rgba(15,23,42,0.05)\" stroke-width=\"1\"/>");
        }
        for (int gy = 26; gy < STAGE_H; gy += 32) {
            grid.append("<line x1=\"0\" y1=\"").append(gy).append("\" x2=\"").append(STAGE_W)
                    .append("\" y2=\"").append(gy).append("\" stroke=\"rgba(15,23,42,0.05)\" stroke-width=\"1\"/>");
        }
        return "<defs>"
                + "<linearGradient id=\"bg-g\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\">"
                + "<stop offset=\"0%\" stop-color=\"" + p[0] + "\"/>"
                + "<stop offset=\"52%\" stop-color=\"" + p[1] + "\"/>"
                + "<stop offset=\"100%\" stop-color=\"" + p[2] + "\"/>"
                + "</linearGradient>"
                + "<radialGradient id=\"orb-1\" cx=\"50%\" cy=\"50%\" r=\"50%\">"
                + "<stop offset=\"0%\" stop-color=\"" + p[3] + "\" stop-opacity=\"0.55\"/>"
                + "<stop offset=\"100%\" stop-color=\"" + p[3] + "\" stop-opacity=\"0\"/>"
                + "</radialGradient>"
                + "<radialGradient id=\"orb-2\" cx=\"50%\" cy=\"50%\" r=\"50%\">"
                + "<stop offset=\"0%\" stop-color=\"" + p[4] + "\" stop-opacity=\"0.48\"/>"
                + "<stop offset=\"100%\" stop-color=\"" + p[4] + "\" stop-opacity=\"0\"/>"
                + "</radialGradient>"
                + "<radialGradient id=\"orb-3\" cx=\"50%\" cy=\"50%\" r=\"50%\">"
                + "<stop offset=\"0%\" stop-color=\"" + p[5] + "\" stop-opacity=\"0.44\"/>"
                + "<stop offset=\"100%\" stop-color=\"" + p[5] + "\" stop-opacity=\"0\"/>"
                + "</radialGradient>"
                + "</defs>"
                + "<rect width=\"" + STAGE_W + "\" height=\"" + STAGE_H + "\" fill=\"url(#bg-g)\"/>"
                + grid
                + "<circle cx=\"" + orb1X + "\" cy=\"" + orb1Y + "\" r=\"76\" fill=\"url(#orb-1)\"/>"
                + "<circle cx=\"" + orb2X + "\" cy=\"" + orb2Y + "\" r=\"82\" fill=\"url(#orb-2)\"/>"
                + "<circle cx=\"" + orb3X + "\" cy=\"" + orb3Y + "\" r=\"68\" fill=\"url(#orb-3)\"/>"
                + "<path d=\"M 0 " + waveY1 + " Q 85 " + (waveY1 - 36) + " 165 " + (waveY1 - 6) + " T " + STAGE_W + " " + (waveY1 - 14) + " L " + STAGE_W + " " + STAGE_H + " L 0 " + STAGE_H + " Z\" fill=\"" + p[3] + "\" fill-opacity=\"0.22\"/>"
                + "<path d=\"M 0 " + waveY2 + " Q 95 " + (waveY2 + 24) + " 195 " + (waveY2 - 18) + " T " + STAGE_W + " " + (waveY2 + 8) + " L " + STAGE_W + " " + STAGE_H + " L 0 " + STAGE_H + " Z\" fill=\"" + p[4] + "\" fill-opacity=\"0.26\"/>"
                + "<rect x=\"" + cardX + "\" y=\"" + cardY + "\" width=\"54\" height=\"32\" rx=\"9\" fill=\"rgba(255,255,255,0.45)\" stroke=\"rgba(255,255,255,0.75)\" stroke-width=\"1\"/>"
                + "<circle cx=\"" + dotX + "\" cy=\"" + dotY + "\" r=\"14\" fill=\"rgba(255,255,255,0.36)\" stroke=\"rgba(255,255,255,0.68)\" stroke-width=\"1\"/>"
                + "<polygon points=\"" + triX + "," + triY + " " + (triX + 26) + "," + (triY + 34) + " " + (triX - 20) + "," + (triY + 30) + "\" fill=\"" + p[5] + "\" fill-opacity=\"0.24\"/>";
    }

    private static String toSvgDataUri(String svg) {
        return "data:image/svg+xml;base64," + Base64.getEncoder().encodeToString(svg.getBytes(StandardCharsets.UTF_8));
    }

    private int randomInt(int minInclusive, int maxExclusive) {
        return minInclusive + secureRandom.nextInt(maxExclusive - minInclusive);
    }

    private String signTokenId(String tokenId, String ip) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(hmacKey, "HmacSHA256"));
            byte[] out = mac.doFinal((tokenId + "|" + ip).getBytes(StandardCharsets.UTF_8));
            return Base64.getUrlEncoder().withoutPadding().encodeToString(out);
        } catch (Exception ex) {
            throw new IllegalStateException("HMAC failure", ex);
        }
    }

    private static String hashIp(String ip) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                    .digest((ip == null ? "" : ip).getBytes(StandardCharsets.UTF_8));
            return Base64.getUrlEncoder().withoutPadding().encodeToString(digest);
        } catch (Exception ex) {
            throw new IllegalStateException("SHA-256 failure", ex);
        }
    }

    private record SvgPair(String bgImage, String pieceImage) {
    }
}
