# Каталог товаров (ЛР3, java-app): сборка Maven вместе с тестами JUnit, запуск на JRE.
FROM maven:3.9.9-eclipse-temurin-21-alpine AS build
WORKDIR /build
COPY pom.xml ./
RUN mvn -B -q dependency:go-offline
COPY src ./src
RUN mvn -B -q package dependency:copy-dependencies -DincludeScope=runtime -DoutputDirectory=target/lib

FROM eclipse-temurin:21.0.5_11-jre-alpine
RUN addgroup -S app && adduser -S -G app app \
    && mkdir /data && chown app:app /data
WORKDIR /app
COPY --from=build /build/target/lib ./lib
COPY --from=build /build/target/catalog.jar ./
USER app
ENV CATALOG_DB=/data/catalog.db \
    PORT=8080
EXPOSE 8080
CMD ["java", "-cp", "catalog.jar:lib/*", "ru.mirea.emelyanov.CatalogServer"]
