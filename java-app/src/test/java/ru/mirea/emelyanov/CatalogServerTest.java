package ru.mirea.emelyanov;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Path;
import java.util.concurrent.atomic.AtomicLong;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

// HTTP API каталога: сервер на свободном порту, база - во временной папке, часы фиксированы
class CatalogServerTest {

    // 2026-12-22T10:00:00Z
    private static final long NOW = 1_797_933_600_000L;

    @TempDir
    Path dir;

    private final AtomicLong clock = new AtomicLong(NOW);
    private final HttpClient http = HttpClient.newHttpClient();
    private DatabaseStorage storage;
    private CatalogServer server;

    @BeforeEach
    void startServer() throws IOException {
        storage = new DatabaseStorage(dir.resolve("catalog.db"));
        server = new CatalogServer(storage, clock::get, 0);
        server.start();
    }

    @AfterEach
    void stopServer() {
        server.stop();
        storage.close();
    }

    private HttpResponse<String> get(String path) throws Exception {
        HttpRequest request = HttpRequest.newBuilder(uri(path)).GET().build();
        return http.send(request, HttpResponse.BodyHandlers.ofString());
    }

    private HttpResponse<String> post(String path, String form) throws Exception {
        HttpRequest request = HttpRequest.newBuilder(uri(path))
                .header("Content-Type", "application/x-www-form-urlencoded")
                .POST(HttpRequest.BodyPublishers.ofString(form))
                .build();
        return http.send(request, HttpResponse.BodyHandlers.ofString());
    }

    private URI uri(String path) {
        return URI.create("http://localhost:" + server.port() + path);
    }

    private void addProducts(int count) {
        for (int i = 1; i <= count; i++) {
            storage.addWarehouseProduct(new Product("Товар " + i, i * 10.0, 0, NOW + i * 1000L));
        }
    }

    @Test
    void TestHealth() throws Exception {
        HttpResponse<String> response = get("/health");

        assertEquals(200, response.statusCode());
        assertEquals("{\"status\":\"ok\"}", response.body());
    }

    @Test
    void TestListNewestFirstWithLimitAndPage() throws Exception {
        addProducts(3);

        String first = get("/products?limit=2&page=1").body();
        String second = get("/products?limit=2&page=2").body();

        assertTrue(first.startsWith("{\"total\":3,\"page\":1,\"limit\":2,\"items\":["), first);
        assertTrue(first.indexOf("Товар 3") < first.indexOf("Товар 2"), first);
        assertFalse(first.contains("Товар 1"), first);
        assertTrue(second.contains("Товар 1"), second);
        assertFalse(second.contains("Товар 2"), second);
    }

    @Test
    void TestListDefaultsAndPageAfterEnd() throws Exception {
        addProducts(12);

        String byDefault = get("/products").body();
        String afterEnd = get("/products?page=5").body();

        assertTrue(byDefault.startsWith("{\"total\":12,\"page\":1,\"limit\":10,"), byDefault);
        assertEquals(10, byDefault.split("\"name\"").length - 1);
        assertEquals("{\"total\":12,\"page\":5,\"limit\":10,\"items\":[]}", afterEnd);
    }

    @Test
    void TestListRejectsBadLimitAndPage() throws Exception {
        for (String query : new String[] {"limit=0", "limit=101", "limit=abc", "page=0", "page=-1", "page=1.5"}) {
            HttpResponse<String> response = get("/products?" + query);

            assertEquals(400, response.statusCode(), query);
            assertTrue(response.body().startsWith("{\"detail\":"), query);
        }
    }

    @Test
    void TestAddProductStoresItAndReturnsIt() throws Exception {
        HttpResponse<String> response = post("/products", "name=+%D0%9A%D0%BE%D1%84%D0%B5+&price=150.5&shelf_life_seconds=3600");

        assertEquals(201, response.statusCode());
        assertEquals("{\"name\":\"Кофе\",\"price\":150.5,\"shelf_life_seconds\":3600,"
                + "\"created_at\":\"2026-12-22T10:00:00Z\"}", response.body());
        assertEquals(1, storage.warehouseProducts().size());
        assertEquals("Кофе", storage.warehouseProducts().get(0).getName());
    }

    @Test
    void TestAddedProductIsFirstInList() throws Exception {
        addProducts(2);
        clock.set(NOW + 60_000);

        post("/products", "name=Новый&price=1&shelf_life_seconds=0");
        String list = get("/products?limit=1").body();

        assertTrue(list.contains("\"name\":\"Новый\""), list);
    }

    @Test
    void TestAddProductRejectsBadForm() throws Exception {
        String[] forms = {
                "price=1",
                "name=+++&price=1",
                "name=" + "я".repeat(101) + "&price=1",
                "name=A",
                "name=A&price=-1",
                "name=A&price=1000001",
                "name=A&price=NaN",
                "name=A&price=Infinity",
                "name=A&price=abc",
                "name=A&price=1&shelf_life_seconds=-1",
                "name=A&price=1&shelf_life_seconds=315360001",
                "name=%ZZ&price=1",
        };
        for (String form : forms) {
            HttpResponse<String> response = post("/products", form);

            assertEquals(400, response.statusCode(), form);
        }
        assertTrue(storage.warehouseProducts().isEmpty());
    }

    @Test
    void TestUnknownPathAndMethod() throws Exception {
        HttpResponse<String> missing = get("/nothing");
        HttpResponse<String> delete = http.send(
                HttpRequest.newBuilder(uri("/products")).DELETE().build(), HttpResponse.BodyHandlers.ofString());

        assertEquals(404, missing.statusCode());
        assertEquals(405, delete.statusCode());
        assertEquals("GET, POST", delete.headers().firstValue("Allow").orElse(""));
    }

    @Test
    void TestJsonEscapesQuotesAndControlCharacters() {
        assertEquals("\"a\\\"b\\\\c\\nd\\u0001\"", CatalogServer.jsonString("a\"b\\c\nd\u0001"));
    }

    @Test
    void TestSeedFillsEmptyCatalogOnce() {
        server.seedIfEmpty();
        int seeded = storage.warehouseProducts().size();
        server.seedIfEmpty();

        assertTrue(seeded >= 10);
        assertEquals(seeded, storage.warehouseProducts().size());
    }
}
