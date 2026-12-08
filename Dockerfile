FROM maven:3.9.11-eclipse-temurin-17-alpine AS build
WORKDIR /workspace
COPY pom.xml .
COPY inventory-service/pom.xml inventory-service/pom.xml
COPY order-service/pom.xml order-service/pom.xml
COPY inventory-service/src/main inventory-service/src/main
COPY order-service/src/main order-service/src/main
RUN mvn -B -Dmaven.test.skip=true package

FROM eclipse-temurin:17-jre-alpine AS runtime
WORKDIR /app
ENTRYPOINT ["java", "-jar", "/app/service.jar"]

FROM runtime AS inventory
COPY --from=build /workspace/inventory-service/target/inventory-service-*.jar /app/service.jar

FROM runtime AS orders
COPY --from=build /workspace/order-service/target/order-service-*.jar /app/service.jar
