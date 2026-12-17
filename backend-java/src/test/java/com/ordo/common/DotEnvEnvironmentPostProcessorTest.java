package com.ordo.common;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.core.env.MapPropertySource;
import org.springframework.core.env.StandardEnvironment;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

class DotEnvEnvironmentPostProcessorTest {

    @Test
    void parsesUtf8BomCommentsQuotesAndExportPrefix(@TempDir Path tempDir) throws Exception {
        Path env = tempDir.resolve(".env");
        String content = "\uFEFF# comment\n"
                + "MAIL_MODE=smtp\n"
                + "export SMTP_HOST=\"smtp.yeah.net\"\n"
                + "MAIL_FROM_NAME='Ordo'\n"
                + "EMPTY_VAL=\n";
        Files.writeString(env, content, StandardCharsets.UTF_8);

        Map<String, Object> parsed = DotEnvEnvironmentPostProcessor.parseDotEnv(env);
        assertEquals("smtp", parsed.get("MAIL_MODE"));
        assertEquals("smtp.yeah.net", parsed.get("SMTP_HOST"));
        assertEquals("Ordo", parsed.get("MAIL_FROM_NAME"));
        assertEquals("", parsed.get("EMPTY_VAL"));
    }

    @Test
    void resolvesParentEnvAndRespectsHigherPriorityProperties(@TempDir Path tempDir) throws Exception {
        Path parentEnv = tempDir.resolve(".env");
        Files.writeString(parentEnv, "MAIL_MODE=smtp\nSMTP_PORT=465\n", StandardCharsets.UTF_8);
        Path childDir = Files.createDirectory(tempDir.resolve("backend-java"));

        Path resolved = DotEnvEnvironmentPostProcessor.resolveEnvFile(childDir);
        assertEquals(parentEnv, resolved);

        StandardEnvironment env = new StandardEnvironment();
        env.getPropertySources().addFirst(new MapPropertySource("override", Map.of("MAIL_MODE", "console")));
        DotEnvEnvironmentPostProcessor.loadIntoEnvironment(env, resolved);

        assertEquals("console", env.getProperty("MAIL_MODE"));
        assertEquals("465", env.getProperty("SMTP_PORT"));
        assertNull(env.getProperty("NON_EXISTENT"));
    }

    @Test
    void bindsOrdoPropertiesMailFromDotEnv() {
        StandardEnvironment env = new StandardEnvironment();
        env.getPropertySources().addFirst(new MapPropertySource("test-yaml", Map.of(
                "ordo.mail.mode", "${MAIL_MODE:console}",
                "ordo.mail.from", "${MAIL_FROM:no-reply@ordo.local}",
                "ordo.mail.from-name", "${MAIL_FROM_NAME:Ordo}"
        )));
        env.getPropertySources().addLast(new MapPropertySource("test-dotenv", Map.of(
                "MAIL_MODE", "smtp",
                "MAIL_FROM", "sender@yeah.net",
                "MAIL_FROM_NAME", "Ordo"
        )));

        OrdoProperties bound = Binder.get(env).bind("ordo", OrdoProperties.class).get();
        assertEquals("smtp", bound.mail().mode());
        assertEquals("sender@yeah.net", bound.mail().from());
        assertEquals("Ordo", bound.mail().fromName());
    }
}
