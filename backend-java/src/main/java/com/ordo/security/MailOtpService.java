package com.ordo.security;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import jakarta.mail.MessagingException;
import jakarta.mail.internet.MimeMessage;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.mail.MailException;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.mail.javamail.MimeMessageHelper;
import org.springframework.stereotype.Service;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.io.UnsupportedEncodingException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

@Service
public class MailOtpService {

    private static final Logger log = LoggerFactory.getLogger(MailOtpService.class);
    private static final String CODE_PREFIX = "auth:mailcode:";
    private static final String COOLDOWN_PREFIX = "auth:mailcd:";
    private static final long OTP_TTL_SECONDS = 600;
    private static final long COOLDOWN_SECONDS = 60;
    private static final int MAX_ATTEMPTS = 5;
    private static final int MAX_DEV_INBOX = 100;

    private final StringRedisTemplate redisTemplate;
    private final OrdoProperties properties;
    private final ObjectProvider<JavaMailSender> mailSenderProvider;
    private final byte[] otpSecret;
    private final SecureRandom secureRandom = new SecureRandom();
    private final Deque<Map<String, Object>> devInbox = new ArrayDeque<>();

    public MailOtpService(
            StringRedisTemplate redisTemplate,
            OrdoProperties properties,
            ObjectProvider<JavaMailSender> mailSenderProvider
    ) {
        this.redisTemplate = redisTemplate;
        this.properties = properties;
        this.mailSenderProvider = mailSenderProvider;
        this.otpSecret = properties.auth().emailOtpSecret().getBytes(StandardCharsets.UTF_8);
    }

    public void checkAndSetCooldown(String purpose, String email) {
        String key = COOLDOWN_PREFIX + purpose + ":" + email;
        Boolean acquired = redisTemplate.opsForValue().setIfAbsent(key, "1", Duration.ofSeconds(COOLDOWN_SECONDS));
        if (!Boolean.TRUE.equals(acquired)) {
            Long ttl = redisTemplate.getExpire(key);
            long waitSec = (ttl != null && ttl > 0) ? ttl : COOLDOWN_SECONDS;
            throw new ApiException(
                    HttpStatus.TOO_MANY_REQUESTS,
                    "发送过于频繁，请约 " + waitSec + " 秒后再获取验证码。",
                    "RATE_LIMITED"
            );
        }
    }

    public void releaseCooldown(String purpose, String email) {
        String key = COOLDOWN_PREFIX + purpose + ":" + email;
        redisTemplate.delete(key);
    }

    public void issueAndSendCode(String email, String purpose) {
        String code = String.format("%06d", secureRandom.nextInt(1_000_000));
        String codeHash = hashOtpCode(email, purpose, code);
        String nowIso = Instant.now().toString();

        sendEmail(email, purpose, code, nowIso);

        String key = CODE_PREFIX + purpose + ":" + email;
        Map<String, String> hash = new LinkedHashMap<>();
        hash.put("codeHash", codeHash);
        hash.put("attempts", "0");
        hash.put("createdAt", nowIso);
        redisTemplate.opsForHash().putAll(key, hash);
        redisTemplate.expire(key, Duration.ofSeconds(OTP_TTL_SECONDS));
    }

    public void verifyAndConsume(String email, String purpose, String code) {
        if (code == null || !code.trim().matches("^\\d{6}$")) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请输入 6 位数字验证码。");
        }
        String cleanCode = code.trim();
        String key = CODE_PREFIX + purpose + ":" + email;
        Map<Object, Object> entry = redisTemplate.opsForHash().entries(key);
        if (entry == null || entry.isEmpty()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "验证码已过期或不存在，请重新发送。");
        }

        String expectedHash = String.valueOf(entry.get("codeHash"));
        String actualHash = hashOtpCode(email, purpose, cleanCode);
        boolean matched = MessageDigest.isEqual(
                actualHash.getBytes(StandardCharsets.UTF_8),
                expectedHash.getBytes(StandardCharsets.UTF_8)
        );
        if (!matched) {
            Long attempts = redisTemplate.opsForHash().increment(key, "attempts", 1);
            if (attempts != null && attempts >= MAX_ATTEMPTS) {
                redisTemplate.delete(key);
                throw new ApiException(HttpStatus.BAD_REQUEST, "该验证码已连续输错 5 次，已作废，请重新获取验证码。");
            }
            throw new ApiException(HttpStatus.BAD_REQUEST, "验证码不正确或已失效，请核对后重试。");
        }

        redisTemplate.delete(key);
    }

    public List<Map<String, Object>> listDevInbox(String emailFilter) {
        String normalized = (emailFilter == null) ? "" : emailFilter.trim().toLowerCase(Locale.ROOT);
        synchronized (devInbox) {
            List<Map<String, Object>> out = new ArrayList<>();
            for (Map<String, Object> msg : devInbox) {
                if (normalized.isEmpty() || normalized.equals(String.valueOf(msg.get("to")))) {
                    out.add(msg);
                }
            }
            return out;
        }
    }

    private void sendEmail(String to, String purpose, String code, String createdAt) {
        String subject = switch (purpose) {
            case "register" -> "Ordo 注册验证码：" + code;
            case "login" -> "Ordo 登录验证码：" + code;
            case "reset_password" -> "Ordo 重置密码验证码：" + code;
            default -> "Ordo 验证码：" + code;
        };
        String body = "你的 Ordo 验证码是：" + code + "，10 分钟内有效。如非本人操作请忽略。";

        String mode = properties.mail().mode() == null ? "console" : properties.mail().mode().trim().toLowerCase(Locale.ROOT);
        if ("smtp".equals(mode)) {
            JavaMailSender sender = mailSenderProvider.getIfAvailable();
            if (sender == null) {
                throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "邮件服务未配置完成，请检查 SMTP 参数。", "MAIL_NOT_CONFIGURED");
            }
            String fromAddress = properties.mail().from() == null ? "" : properties.mail().from().trim();
            String fromName = properties.mail().fromName() == null ? "Ordo" : properties.mail().fromName().trim();
            if (fromAddress.isEmpty() || "no-reply@ordo.local".equalsIgnoreCase(fromAddress)) {
                throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "发件人邮箱（MAIL_FROM）尚未配置，请填写与 SMTP 账号一致的邮箱地址。", "MAIL_NOT_CONFIGURED");
            }
            try {
                MimeMessage mimeMessage = sender.createMimeMessage();
                MimeMessageHelper helper = new MimeMessageHelper(mimeMessage, false, StandardCharsets.UTF_8.name());
                if (fromName.isEmpty()) {
                    helper.setFrom(fromAddress);
                } else {
                    helper.setFrom(fromAddress, fromName);
                }
                helper.setTo(to);
                helper.setSubject(subject);
                helper.setText(body, false);
                sender.send(mimeMessage);
                log.info("[SMTP MAIL] sent purpose={} to={}", purpose, maskEmail(to));
            } catch (MailException | MessagingException | UnsupportedEncodingException ex) {
                log.warn("[SMTP MAIL] failed purpose={} to={} error={}", purpose, maskEmail(to), ex.getClass().getSimpleName());
                throw new ApiException(
                        HttpStatus.BAD_GATEWAY,
                        "验证码邮件发送失败，请稍后重试；若持续失败请检查 SMTP 服务器、端口（如 465 SSL）与授权码配置。",
                        "MAIL_SEND_FAILED"
                );
            }
        } else {
            log.info("[DEV MAIL] to={} purpose={} code={} (valid 10m)", to, purpose, code);
            Map<String, Object> record = new LinkedHashMap<>();
            record.put("to", to);
            record.put("purpose", purpose);
            record.put("code", code);
            record.put("subject", subject);
            record.put("createdAt", createdAt);
            synchronized (devInbox) {
                devInbox.addFirst(record);
                while (devInbox.size() > MAX_DEV_INBOX) {
                    devInbox.removeLast();
                }
            }
        }
    }

    private String maskEmail(String email) {
        if (email == null || email.isBlank()) {
            return "***";
        }
        int at = email.indexOf('@');
        if (at <= 1) {
            return "***" + (at >= 0 ? email.substring(at) : "");
        }
        return email.charAt(0) + "***" + email.substring(at);
    }

    private String hashOtpCode(String email, String purpose, String code) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(otpSecret, "HmacSHA256"));
            byte[] out = mac.doFinal((purpose + "\0" + email + "\0" + code).getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(out);
        } catch (Exception ex) {
            throw new IllegalStateException("HMAC failure", ex);
        }
    }
}
