package com.ordo.common;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import javax.crypto.Cipher;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Base64;
import java.util.HexFormat;

@Service
public class CryptoService {

    private static final byte[] HKDF_INFO = "solo-workbench:byok:v1".getBytes(StandardCharsets.UTF_8);
    private static final int SALT_LEN = 16;
    private static final int IV_LEN = 12;
    private static final int TAG_BITS = 128;
    private static final int TAG_LEN = 16;

    private final byte[] masterKeyBytes;
    private final SecureRandom secureRandom = new SecureRandom();

    public CryptoService(OrdoProperties properties) {
        this.masterKeyBytes = decodeMasterKey(properties.auth().masterKey());
    }

    static byte[] decodeMasterKey(String rawKey) {
        if (rawKey == null || rawKey.isBlank()) {
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "缺少有效的主密钥配置。");
        }
        String trimmed = rawKey.trim();
        if (trimmed.matches("^[0-9a-fA-F]{64,}$") && trimmed.length() % 2 == 0) {
            return HexFormat.of().parseHex(trimmed);
        }
        byte[] raw = trimmed.getBytes(StandardCharsets.UTF_8);
        if (raw.length >= 32) {
            return raw;
        }
        try {
            return MessageDigest.getInstance("SHA-256").digest(raw);
        } catch (Exception ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }

    public String encryptSecret(String plaintext, long userId, String providerId) {
        if (plaintext == null || plaintext.isEmpty()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "待加密的 API 密钥不能为空。");
        }
        byte[] aad = buildAad(userId, providerId);
        byte[] salt = new byte[SALT_LEN];
        byte[] iv = new byte[IV_LEN];
        secureRandom.nextBytes(salt);
        secureRandom.nextBytes(iv);

        byte[] derivedKey = hkdfSha256(masterKeyBytes, salt, HKDF_INFO, 32);
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(derivedKey, "AES"), new GCMParameterSpec(TAG_BITS, iv));
            cipher.updateAAD(aad);
            byte[] combined = cipher.doFinal(plaintext.getBytes(StandardCharsets.UTF_8));
            int cipherLen = combined.length - TAG_LEN;
            byte[] ciphertext = Arrays.copyOfRange(combined, 0, cipherLen);
            byte[] tag = Arrays.copyOfRange(combined, cipherLen, combined.length);

            Base64.Encoder b64 = Base64.getEncoder();
            return "v1:" + b64.encodeToString(salt) + ":" + b64.encodeToString(iv)
                    + ":" + b64.encodeToString(tag) + ":" + b64.encodeToString(ciphertext);
        } catch (Exception ex) {
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "模型密钥加密失败。");
        } finally {
            Arrays.fill(derivedKey, (byte) 0);
        }
    }

    public String decryptSecret(String envelope, long userId, String providerId) {
        if (envelope == null || !envelope.startsWith("v1:")) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "已保存的模型密钥格式不受支持。");
        }
        String[] parts = envelope.split(":");
        if (parts.length != 5) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "已保存的模型密钥格式损坏。");
        }
        byte[] salt;
        byte[] iv;
        byte[] tag;
        byte[] ciphertext;
        try {
            Base64.Decoder dec = Base64.getDecoder();
            salt = dec.decode(parts[1]);
            iv = dec.decode(parts[2]);
            tag = dec.decode(parts[3]);
            ciphertext = dec.decode(parts[4]);
        } catch (IllegalArgumentException ex) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "已保存的模型密钥数据已损坏。");
        }
        if (salt.length != SALT_LEN || iv.length != IV_LEN || tag.length != TAG_LEN || ciphertext.length == 0) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "已保存的模型密钥数据已损坏。");
        }

        byte[] aad = buildAad(userId, providerId);
        byte[] derivedKey = hkdfSha256(masterKeyBytes, salt, HKDF_INFO, 32);
        try {
            byte[] combined = new byte[ciphertext.length + tag.length];
            System.arraycopy(ciphertext, 0, combined, 0, ciphertext.length);
            System.arraycopy(tag, 0, combined, ciphertext.length, tag.length);

            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, new SecretKeySpec(derivedKey, "AES"), new GCMParameterSpec(TAG_BITS, iv));
            cipher.updateAAD(aad);
            byte[] plainBytes = cipher.doFinal(combined);
            return new String(plainBytes, StandardCharsets.UTF_8);
        } catch (Exception ex) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "模型密钥解密失败，可能主密钥已更换、密文损坏或账号归属不匹配。");
        } finally {
            Arrays.fill(derivedKey, (byte) 0);
        }
    }

    public String maskKeyHint(String rawKey) {
        if (rawKey == null) return "";
        String trimmed = rawKey.trim();
        if (trimmed.isEmpty()) return "";
        if (trimmed.length() <= 10) return "••••••••";
        return trimmed.substring(0, 5) + "••••••" + trimmed.substring(trimmed.length() - 4);
    }

    private static byte[] buildAad(long userId, String providerId) {
        String pid = providerId == null ? "" : providerId.trim();
        if (userId <= 0 || pid.isEmpty()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "加密上下文缺少有效的用户或渠道标识。");
        }
        return (userId + ":" + pid).getBytes(StandardCharsets.UTF_8);
    }

    // RFC 5869 HKDF-SHA256
    private static byte[] hkdfSha256(byte[] ikm, byte[] salt, byte[] info, int length) {
        try {
            Mac extract = Mac.getInstance("HmacSHA256");
            extract.init(new SecretKeySpec(salt, "HmacSHA256"));
            byte[] prk = extract.doFinal(ikm);

            Mac expand = Mac.getInstance("HmacSHA256");
            expand.init(new SecretKeySpec(prk, "HmacSHA256"));
            byte[] okm = new byte[length];
            byte[] t = new byte[0];
            int offset = 0;
            byte counter = 1;
            while (offset < length) {
                expand.reset();
                expand.update(t);
                expand.update(info);
                expand.update(counter);
                t = expand.doFinal();
                int toCopy = Math.min(t.length, length - offset);
                System.arraycopy(t, 0, okm, offset, toCopy);
                offset += toCopy;
                counter++;
            }
            Arrays.fill(prk, (byte) 0);
            return okm;
        } catch (Exception ex) {
            throw new IllegalStateException("HKDF-SHA256 failure", ex);
        }
    }
}
