package com.ordo.security;

import com.ordo.common.ApiException;
import com.ordo.common.OrdoProperties;
import jakarta.mail.Message;
import jakarta.mail.Session;
import jakarta.mail.internet.InternetAddress;
import jakarta.mail.internet.MimeMessage;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.data.redis.core.HashOperations;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.mail.MailSendException;
import org.springframework.mail.javamail.JavaMailSender;

import java.time.Duration;
import java.util.Map;
import java.util.Properties;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class MailOtpServiceTest {

    private StringRedisTemplate redisTemplate;
    private HashOperations<String, Object, Object> hashOps;
    private JavaMailSender mailSender;
    private ObjectProvider<JavaMailSender> mailSenderProvider;

    @SuppressWarnings("unchecked")
    @BeforeEach
    void setUp() {
        redisTemplate = mock(StringRedisTemplate.class);
        hashOps = mock(HashOperations.class);
        when(redisTemplate.opsForHash()).thenReturn(hashOps);
        mailSender = mock(JavaMailSender.class);
        mailSenderProvider = mock(ObjectProvider.class);
        when(mailSenderProvider.getIfAvailable()).thenReturn(mailSender);
    }

    @Test
    void smtpModeSendsPlainTextMimeMessageWithDisplayNameAndKeepsDevInboxEmpty() throws Exception {
        OrdoProperties props = new OrdoProperties(
                "test-token",
                null,
                null,
                new OrdoProperties.Mail("smtp", "sender@yeah.net", "Ordo"),
                null
        );
        MimeMessage mimeMessage = new MimeMessage(Session.getInstance(new Properties()));
        when(mailSender.createMimeMessage()).thenReturn(mimeMessage);

        MailOtpService service = new MailOtpService(redisTemplate, props, mailSenderProvider);
        service.issueAndSendCode("target@yeah.net", "register");

        verify(mailSender).send(mimeMessage);
        InternetAddress from = (InternetAddress) mimeMessage.getFrom()[0];
        assertEquals("sender@yeah.net", from.getAddress());
        assertEquals("Ordo", from.getPersonal());
        assertEquals("target@yeah.net", ((InternetAddress) mimeMessage.getRecipients(Message.RecipientType.TO)[0]).getAddress());
        assertTrue(mimeMessage.getSubject().startsWith("Ordo 注册验证码："));
        assertTrue(String.valueOf(mimeMessage.getContent()).contains("10 分钟内有效"));
        assertTrue(service.listDevInbox("").isEmpty());
        verify(hashOps).putAll(eq("auth:mailcode:register:target@yeah.net"), anyMap());
        verify(redisTemplate).expire(eq("auth:mailcode:register:target@yeah.net"), eq(Duration.ofSeconds(600)));
    }

    @Test
    void smtpModeFailureThrowsBadGatewayWithoutStoringOtp() {
        OrdoProperties props = new OrdoProperties(
                "test-token",
                null,
                null,
                new OrdoProperties.Mail("smtp", "sender@yeah.net", "Ordo"),
                null
        );
        MimeMessage mimeMessage = new MimeMessage(Session.getInstance(new Properties()));
        when(mailSender.createMimeMessage()).thenReturn(mimeMessage);
        doThrow(new MailSendException("535 auth failed")).when(mailSender).send(any(MimeMessage.class));

        MailOtpService service = new MailOtpService(redisTemplate, props, mailSenderProvider);
        ApiException ex = assertThrows(ApiException.class, () -> service.issueAndSendCode("target@yeah.net", "register"));

        assertEquals(HttpStatus.BAD_GATEWAY, ex.getStatus());
        assertEquals("MAIL_SEND_FAILED", ex.getCode());
        verify(hashOps, never()).putAll(any(), anyMap());
    }

    @Test
    void smtpModeRejectsPlaceholderFromAddress() {
        OrdoProperties props = new OrdoProperties(
                "test-token",
                null,
                null,
                new OrdoProperties.Mail("smtp", "no-reply@ordo.local", "Ordo"),
                null
        );

        MailOtpService service = new MailOtpService(redisTemplate, props, mailSenderProvider);
        ApiException ex = assertThrows(ApiException.class, () -> service.issueAndSendCode("target@yeah.net", "register"));

        assertEquals(HttpStatus.INTERNAL_SERVER_ERROR, ex.getStatus());
        assertEquals("MAIL_NOT_CONFIGURED", ex.getCode());
        verify(mailSender, never()).send(any(MimeMessage.class));
    }

    @Test
    void releaseCooldownDeletesRedisKey() {
        OrdoProperties props = new OrdoProperties("test-token", null, null, null, null);
        MailOtpService service = new MailOtpService(redisTemplate, props, mailSenderProvider);

        service.releaseCooldown("register", "target@yeah.net");

        verify(redisTemplate).delete("auth:mailcd:register:target@yeah.net");
    }

    @Test
    void consoleModeStoresCodeInDevInboxAndDoesNotInvokeMailSender() {
        OrdoProperties props = new OrdoProperties("test-token", null, null, null, null);
        MailOtpService service = new MailOtpService(redisTemplate, props, mailSenderProvider);

        service.issueAndSendCode("target@yeah.net", "login");

        verify(mailSender, never()).send(any(MimeMessage.class));
        assertEquals(1, service.listDevInbox("target@yeah.net").size());
        Map<String, Object> record = service.listDevInbox("target@yeah.net").get(0);
        assertEquals("login", record.get("purpose"));
        assertTrue(String.valueOf(record.get("code")).matches("^\\d{6}$"));
    }
}
