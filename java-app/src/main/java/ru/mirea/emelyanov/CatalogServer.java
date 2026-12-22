package ru.mirea.emelyanov;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.LongSupplier;

// HTTP API каталога для веб-приложения ToDo (ЛР3, java-app): список товаров склада по страницам и добавление.
// Данные хранит DatabaseStorage из ПЗ-8 (SQLite), ответы - JSON, запрос на добавление - обычная форма.
public class CatalogServer {

    public static final int DEFAULT_PORT = 8080;
    public static final int DEFAULT_LIMIT = 10;
    public static final int MAX_LIMIT = 100;
    public static final int NAME_MAX = 100;
    public static final double PRICE_MAX = 1_000_000;
    public static final int SHELF_LIFE_MAX = 315_360_000; // 10 лет в секундах
    private static final int BODY_MAX = 4096;

    // Товары для пустого каталога: название, цена, срок годности в секундах
    private static final Object[][] SEED = {
            {"Вода питьевая 0,5 л", 60.0, 0},
            {"Кофе американо", 150.0, 3_600},
            {"Хот-дог", 220.0, 86_400},
            {"Шоколадный батончик", 90.0, 0},
            {"Жевательная резинка", 55.0, 0},
            {"Омывающая жидкость 4 л", 450.0, 0},
            {"Моторное масло 1 л", 890.0, 0},
            {"Щётка-скребок", 390.0, 0},
            {"Сэндвич с курицей", 260.0, 259_200},
            {"Энергетический напиток", 130.0, 0},
            {"Влажные салфетки", 120.0, 0},
            {"Ароматизатор для салона", 250.0, 0},
    };

    // Неверный запрос: текст уходит клиенту в поле detail
    private static class BadRequest extends Exception {
        BadRequest(String message) {
            super(message);
        }
    }

    private final DatabaseStorage storage;
    private final LongSupplier clock;
    private final HttpServer server;
    private final ExecutorService executor;

    // port 0 - свободный порт (для тестов)
    public CatalogServer(DatabaseStorage storage, LongSupplier clock, int port) throws IOException {
        this.storage = storage;
        this.clock = clock;
        this.server = HttpServer.create(new InetSocketAddress(port), 0);
        this.executor = Executors.newFixedThreadPool(4);
        server.createContext("/", this::handle);
        server.setExecutor(executor);
    }

    public void start() {
        server.start();
    }

    public void stop() {
        server.stop(0);
        executor.shutdown();
    }

    public int port() {
        return server.getAddress().getPort();
    }

    // Заполняет пустой склад товарами SEED; товары «добавлены» по минуте друг за другом
    public void seedIfEmpty() {
        if (!storage.warehouseProducts().isEmpty()) {
            return;
        }
        long now = clock.getAsLong();
        for (int i = 0; i < SEED.length; i++) {
            long createdAt = now - (SEED.length - i) * 60_000L;
            storage.addWarehouseProduct(new Product((String) SEED[i][0], (Double) SEED[i][1], (Integer) SEED[i][2], createdAt));
        }
    }

    private void handle(HttpExchange exchange) throws IOException {
        try {
            String path = exchange.getRequestURI().getPath();
            String method = exchange.getRequestMethod();
            if (path.equals("/health")) {
                if (method.equals("GET")) {
                    send(exchange, 200, "{\"status\":\"ok\"}");
                } else {
                    methodNotAllowed(exchange, "GET");
                }
            } else if (path.equals("/products")) {
                if (method.equals("GET")) {
                    listProducts(exchange);
                } else if (method.equals("POST")) {
                    addProduct(exchange);
                } else {
                    methodNotAllowed(exchange, "GET, POST");
                }
            } else {
                sendError(exchange, 404, "Нет такого адреса.");
            }
        } catch (BadRequest e) {
            sendError(exchange, 400, e.getMessage());
        } catch (RuntimeException e) {
            System.err.println("Ошибка запроса " + exchange.getRequestURI().getPath() + ": " + e);
            sendError(exchange, 500, "Внутренняя ошибка каталога.");
        } finally {
            exchange.close();
        }
    }

    // GET /products?limit=10&page=1: новые товары первыми, страница за концом - пустой список
    private void listProducts(HttpExchange exchange) throws IOException, BadRequest {
        Map<String, String> query = parseParams(exchange.getRequestURI().getRawQuery());
        int limit = intParam(query, "limit", DEFAULT_LIMIT, 1, MAX_LIMIT, "limit: целое от 1 до " + MAX_LIMIT + ".");
        int page = intParam(query, "page", 1, 1, Integer.MAX_VALUE, "page: целое от 1.");

        // shortcut: страница вырезается из полного списка в памяти; при тысячах товаров - LIMIT/OFFSET в SQL
        List<Product> products = new ArrayList<>(storage.warehouseProducts());
        Collections.reverse(products);
        long from = (long) (page - 1) * limit;
        List<Product> items = from >= products.size()
                ? List.of()
                : products.subList((int) from, (int) Math.min(from + limit, products.size()));

        StringBuilder json = new StringBuilder();
        json.append("{\"total\":").append(products.size())
                .append(",\"page\":").append(page)
                .append(",\"limit\":").append(limit)
                .append(",\"items\":[");
        for (int i = 0; i < items.size(); i++) {
            if (i > 0) {
                json.append(',');
            }
            json.append(productJson(items.get(i)));
        }
        json.append("]}");
        send(exchange, 200, json.toString());
    }

    // POST /products, форма name, price, shelf_life_seconds: товар попадает на склад
    private void addProduct(HttpExchange exchange) throws IOException, BadRequest {
        byte[] body = exchange.getRequestBody().readNBytes(BODY_MAX + 1);
        if (body.length > BODY_MAX) {
            throw new BadRequest("Слишком большой запрос.");
        }
        Map<String, String> form = parseParams(new String(body, StandardCharsets.UTF_8));

        String name = form.getOrDefault("name", "").strip();
        if (name.isEmpty() || name.length() > NAME_MAX) {
            throw new BadRequest("name: от 1 до " + NAME_MAX + " символов.");
        }
        double price;
        try {
            price = Double.parseDouble(form.getOrDefault("price", ""));
        } catch (NumberFormatException e) {
            throw new BadRequest("price: число от 0 до 1000000.");
        }
        if (!Double.isFinite(price) || price < 0 || price > PRICE_MAX) {
            throw new BadRequest("price: число от 0 до 1000000.");
        }
        int shelfLife = intParam(form, "shelf_life_seconds", Product.NO_SHELF_LIFE, 0, SHELF_LIFE_MAX,
                "shelf_life_seconds: целое от 0 до " + SHELF_LIFE_MAX + ".");

        Product product = new Product(name, price, shelfLife, clock.getAsLong());
        storage.addWarehouseProduct(product);
        send(exchange, 201, productJson(product));
    }

    // Параметры вида a=1&b=2 (строка запроса или тело формы); повтор параметра - берётся последний
    static Map<String, String> parseParams(String raw) throws BadRequest {
        Map<String, String> params = new HashMap<>();
        if (raw == null || raw.isEmpty()) {
            return params;
        }
        try {
            for (String pair : raw.split("&")) {
                if (pair.isEmpty()) {
                    continue;
                }
                int eq = pair.indexOf('=');
                String key = eq < 0 ? pair : pair.substring(0, eq);
                String value = eq < 0 ? "" : pair.substring(eq + 1);
                params.put(URLDecoder.decode(key, StandardCharsets.UTF_8), URLDecoder.decode(value, StandardCharsets.UTF_8));
            }
        } catch (IllegalArgumentException e) {
            throw new BadRequest("Неверная кодировка параметров.");
        }
        return params;
    }

    private static int intParam(Map<String, String> params, String name, int byDefault, int min, int max, String message)
            throws BadRequest {
        String value = params.get(name);
        if (value == null) {
            return byDefault;
        }
        try {
            int number = Integer.parseInt(value);
            if (number < min || number > max) {
                throw new BadRequest(message);
            }
            return number;
        } catch (NumberFormatException e) {
            throw new BadRequest(message);
        }
    }

    static String productJson(Product product) {
        String createdAt = Instant.ofEpochMilli(product.getCreatedAtMillis()).truncatedTo(ChronoUnit.SECONDS).toString();
        return "{\"name\":" + jsonString(product.getName())
                + ",\"price\":" + product.getPrice()
                + ",\"shelf_life_seconds\":" + product.getShelfLifeSeconds()
                + ",\"created_at\":" + jsonString(createdAt) + "}";
    }

    // Строка JSON: кавычки, обратная косая черта и управляющие символы экранируются
    static String jsonString(String value) {
        StringBuilder json = new StringBuilder("\"");
        for (char c : value.toCharArray()) {
            switch (c) {
                case '"' -> json.append("\\\"");
                case '\\' -> json.append("\\\\");
                case '\n' -> json.append("\\n");
                case '\r' -> json.append("\\r");
                case '\t' -> json.append("\\t");
                default -> {
                    if (c < 0x20) {
                        json.append(String.format("\\u%04x", (int) c));
                    } else {
                        json.append(c);
                    }
                }
            }
        }
        return json.append('"').toString();
    }

    private static void methodNotAllowed(HttpExchange exchange, String allowed) throws IOException {
        exchange.getResponseHeaders().set("Allow", allowed);
        sendError(exchange, 405, "Метод не поддерживается.");
    }

    private static void sendError(HttpExchange exchange, int status, String detail) throws IOException {
        send(exchange, status, "{\"detail\":" + jsonString(detail) + "}");
    }

    private static void send(HttpExchange exchange, int status, String json) throws IOException {
        byte[] bytes = json.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        exchange.sendResponseHeaders(status, bytes.length);
        try (OutputStream out = exchange.getResponseBody()) {
            out.write(bytes);
        }
    }

    private static String env(String name, String byDefault) {
        String value = System.getenv(name);
        return value == null || value.isEmpty() ? byDefault : value;
    }

    public static void main(String[] args) throws IOException {
        Path dataFile = Path.of(env("CATALOG_DB", "catalog.db"));
        int port = Integer.parseInt(env("PORT", String.valueOf(DEFAULT_PORT)));
        DatabaseStorage storage = new DatabaseStorage(dataFile);
        CatalogServer server = new CatalogServer(storage, System::currentTimeMillis, port);
        server.seedIfEmpty();
        server.start();
        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            server.stop();
            storage.close();
        }));
        System.out.println("Каталог товаров слушает порт " + server.port());
    }
}
