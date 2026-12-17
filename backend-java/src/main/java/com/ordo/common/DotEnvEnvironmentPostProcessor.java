package com.ordo.common;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.env.EnvironmentPostProcessor;
import org.springframework.core.env.ConfigurableEnvironment;
import org.springframework.core.env.MapPropertySource;
import org.springframework.core.env.MutablePropertySources;
import org.springframework.core.env.StandardEnvironment;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Loads local .env (current dir or parent dir) into Spring Environment
 * with lower priority than OS environment variables and CLI args.
 * Skipped automatically during JUnit/Surefire test runs unless explicitly enabled.
 */
public class DotEnvEnvironmentPostProcessor implements EnvironmentPostProcessor {

    static final String PROPERTY_SOURCE_NAME = "ordo-dotenv";

    @Override
    public void postProcessEnvironment(ConfigurableEnvironment environment, SpringApplication application) {
        if (!shouldLoad(environment)) {
            return;
        }
        Path envPath = resolveEnvFile(Path.of(System.getProperty("user.dir", ".")));
        if (envPath == null) {
            return;
        }
        loadIntoEnvironment(environment, envPath);
    }

    static boolean shouldLoad(ConfigurableEnvironment environment) {
        String explicit = environment.getProperty("ordo.dotenv.enabled");
        if (explicit != null) {
            return Boolean.parseBoolean(explicit);
        }
        String cmd = System.getProperty("sun.java.command", "").toLowerCase();
        return !cmd.contains("surefire") && !cmd.contains("junit");
    }

    static Path resolveEnvFile(Path baseDir) {
        Path direct = baseDir.resolve(".env").normalize();
        if (Files.isRegularFile(direct)) {
            return direct;
        }
        Path parent = baseDir.toAbsolutePath().normalize().getParent();
        if (parent != null) {
            Path parentEnv = parent.resolve(".env");
            if (Files.isRegularFile(parentEnv)) {
                return parentEnv;
            }
        }
        return null;
    }

    static void loadIntoEnvironment(ConfigurableEnvironment environment, Path envPath) {
        Map<String, Object> entries = parseDotEnv(envPath);
        if (entries.isEmpty()) {
            return;
        }
        MapPropertySource source = new MapPropertySource(PROPERTY_SOURCE_NAME, entries);
        MutablePropertySources sources = environment.getPropertySources();
        if (sources.contains(StandardEnvironment.SYSTEM_ENVIRONMENT_PROPERTY_SOURCE_NAME)) {
            sources.addAfter(StandardEnvironment.SYSTEM_ENVIRONMENT_PROPERTY_SOURCE_NAME, source);
        } else {
            sources.addLast(source);
        }
    }

    static Map<String, Object> parseDotEnv(Path envPath) {
        Map<String, Object> result = new LinkedHashMap<>();
        List<String> lines;
        try {
            lines = Files.readAllLines(envPath, StandardCharsets.UTF_8);
        } catch (IOException ex) {
            return result;
        }
        for (int i = 0; i < lines.size(); i++) {
            String line = lines.get(i);
            if (i == 0 && !line.isEmpty() && line.charAt(0) == '\uFEFF') {
                line = line.substring(1);
            }
            String trimmed = line.trim();
            if (trimmed.isEmpty() || trimmed.startsWith("#")) {
                continue;
            }
            if (trimmed.startsWith("export ")) {
                trimmed = trimmed.substring("export ".length()).trim();
            }
            int eq = trimmed.indexOf('=');
            if (eq <= 0) {
                continue;
            }
            String key = trimmed.substring(0, eq).trim();
            String value = trimmed.substring(eq + 1).trim();
            if (value.length() >= 2) {
                char first = value.charAt(0);
                char last = value.charAt(value.length() - 1);
                if ((first == '"' && last == '"') || (first == '\'' && last == '\'')) {
                    value = value.substring(1, value.length() - 1);
                }
            }
            if (!key.isEmpty()) {
                result.put(key, value);
            }
        }
        return result;
    }
}
