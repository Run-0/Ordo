# syntax=docker/dockerfile:1.7
# Multi-stage build: Vue 3 SPA -> Spring Boot 3.4.3 Fat JAR -> Minimal JRE 17 Runtime

FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM eclipse-temurin:17-jdk-alpine AS backend-builder
WORKDIR /build/backend-java
COPY backend-java/mvnw backend-java/pom.xml ./
COPY backend-java/.mvn ./.mvn
RUN chmod +x mvnw && ./mvnw -B dependency:go-offline
COPY backend-java/src ./src
COPY --from=frontend-builder /build/frontend/dist ./src/main/resources/static
RUN ./mvnw -B -DskipTests package

FROM eclipse-temurin:17-jre-alpine AS runtime
WORKDIR /app
RUN addgroup -g 1000 -S ordo && adduser -u 1000 -S ordo -G ordo \
    && apk add --no-cache curl tzdata \
    && mkdir -p /data/video_media \
    && chown -R 1000:1000 /app /data/video_media
ENV TZ=Asia/Shanghai \
    SERVER_PORT=8080 \
    STATIC_LOCATIONS=classpath:/static/ \
    JAVA_OPTS="-Xms256m -Xmx512m -XX:+UseG1GC"
COPY --from=backend-builder --chown=ordo:ordo /build/backend-java/target/ordo-backend-*.jar /app/app.jar
USER ordo
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=25s --retries=5 \
  CMD curl -fsS http://127.0.0.1:8080/api/health || exit 1
ENTRYPOINT ["sh", "-c", "exec java $JAVA_OPTS -jar /app/app.jar"]
