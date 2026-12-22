package ru.mirea.emelyanov;

import java.nio.file.Path;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.ArrayList;
import java.util.List;

// Хранилище ассортимента в базе данных SQLite (ПЗ-8).
// Каждый метод выполняет запрос в момент вызова и не держит данных в списках между вызовами.
// Connection и PreparedStatement создаются один раз в конструкторе и используются всеми методами.
// Методы не статические: у каждого объекта хранилища своё подключение к файлу БД.
// Товар на складе: station_id IS NULL. Товар на заправке: station_id указывает на заправку.
public class DatabaseStorage implements AutoCloseable {

    // Товар, истёкший при проверке срока годности; stationName = null, если товар лежал на складе
    public record ExpiredProduct(String stationName, Product product) {
    }

    private static final String PRODUCT_COLUMNS = "SELECT name, price, shelf_life_seconds, created_at_millis";

    private static final String CREATE_STATIONS = "CREATE TABLE IF NOT EXISTS stations ("
            + "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            + "name TEXT NOT NULL UNIQUE)";
    private static final String CREATE_FUELS = "CREATE TABLE IF NOT EXISTS fuels ("
            + "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            + "station_id INTEGER NOT NULL REFERENCES stations(id) ON DELETE CASCADE, "
            + "name TEXT NOT NULL, "
            + "price REAL NOT NULL)";
    private static final String CREATE_PRODUCTS = "CREATE TABLE IF NOT EXISTS products ("
            + "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            + "station_id INTEGER REFERENCES stations(id) ON DELETE CASCADE, "
            + "name TEXT NOT NULL, "
            + "price REAL NOT NULL, "
            + "shelf_life_seconds INTEGER NOT NULL, "
            + "created_at_millis INTEGER NOT NULL)";

    private static final String INSERT_WAREHOUSE_PRODUCT = "INSERT INTO products "
            + "(station_id, name, price, shelf_life_seconds, created_at_millis) VALUES (NULL, ?, ?, ?, ?)";
    private static final String INSERT_STATION_PRODUCT = "INSERT INTO products "
            + "(station_id, name, price, shelf_life_seconds, created_at_millis) "
            + "SELECT id, ?, ?, ?, ? FROM stations WHERE name = ?";
    private static final String DELETE_WAREHOUSE_PRODUCT = "DELETE FROM products WHERE id = "
            + "(SELECT id FROM products WHERE station_id IS NULL AND name = ? ORDER BY id LIMIT 1)";
    private static final String SELECT_WAREHOUSE_PRODUCTS = PRODUCT_COLUMNS
            + " FROM products WHERE station_id IS NULL ORDER BY id";
    private static final String SELECT_STATION_PRODUCTS = PRODUCT_COLUMNS
            + " FROM products WHERE station_id IS NOT NULL ORDER BY id";
    // сначала товары со склада, потом товары заправок - как в списке ассортимента
    private static final String SELECT_ALL_PRODUCTS = PRODUCT_COLUMNS
            + " FROM products ORDER BY (station_id IS NOT NULL), id";

    private static final String INSERT_STATION = "INSERT INTO stations (name) VALUES (?)";
    private static final String COUNT_STATIONS_WITH_NAME = "SELECT COUNT(*) FROM stations WHERE name = ?";
    private static final String INSERT_FUEL = "INSERT INTO fuels (station_id, name, price) "
            + "SELECT id, ?, ? FROM stations WHERE name = ?";
    private static final String DELETE_STATION = "DELETE FROM stations WHERE name = ?";
    private static final String SELECT_STATION_NAMES = "SELECT name FROM stations ORDER BY id";
    private static final String SELECT_FUELS = "SELECT name, price FROM fuels "
            + "WHERE station_id = (SELECT id FROM stations WHERE name = ?) ORDER BY id";
    private static final String SELECT_PRODUCTS_OF_STATION = PRODUCT_COLUMNS
            + " FROM products WHERE station_id = (SELECT id FROM stations WHERE name = ?) ORDER BY id";
    private static final String COUNT_PRODUCTS_OF_STATION = "SELECT COUNT(*) FROM products "
            + "WHERE station_id = (SELECT id FROM stations WHERE name = ?)";
    // если товаров нет, AVG вернёт NULL - заменяем на 0
    private static final String AVERAGE_PRICE_OF_STATION = "SELECT COALESCE(AVG(price), 0) FROM products "
            + "WHERE station_id = (SELECT id FROM stations WHERE name = ?)";

    // Срок годности: 0 секунд означает, что товар не истекает; истёк, когда now >= создан + срок
    private static final String SELECT_EXPIRED = PRODUCT_COLUMNS
            + ", (SELECT name FROM stations WHERE id = products.station_id) FROM products "
            + "WHERE shelf_life_seconds > 0 AND ? >= created_at_millis + shelf_life_seconds * 1000 "
            + "ORDER BY (station_id IS NOT NULL), id";
    private static final String DELETE_EXPIRED = "DELETE FROM products "
            + "WHERE shelf_life_seconds > 0 AND ? >= created_at_millis + shelf_life_seconds * 1000";

    // Регистрируем драйвер SQLite явно: так он находится и при запуске из IDE, и командой java -cp
    static {
        try {
            Class.forName("org.sqlite.JDBC");
        } catch (ClassNotFoundException e) {
            throw new IllegalStateException("Не найден драйвер SQLite (sqlite-jdbc) в classpath.", e);
        }
    }

    private final Connection connection;
    private final PreparedStatement insertWarehouseProduct;
    private final PreparedStatement insertStationProduct;
    private final PreparedStatement deleteWarehouseProduct;
    private final PreparedStatement selectWarehouseProducts;
    private final PreparedStatement selectStationProducts;
    private final PreparedStatement selectAllProducts;
    private final PreparedStatement insertStation;
    private final PreparedStatement countStationsWithName;
    private final PreparedStatement insertFuel;
    private final PreparedStatement deleteStation;
    private final PreparedStatement selectStationNames;
    private final PreparedStatement selectFuels;
    private final PreparedStatement selectProductsOfStation;
    private final PreparedStatement countProductsOfStation;
    private final PreparedStatement averagePriceOfStation;
    private final PreparedStatement selectExpired;
    private final PreparedStatement deleteExpired;
    private boolean closed;

    // Открывает файл базы данных (создаёт его, если его нет) и готовит запросы
    public DatabaseStorage(Path file) {
        try {
            connection = DriverManager.getConnection("jdbc:sqlite:" + file.toAbsolutePath());
            try (Statement statement = connection.createStatement()) {
                // без этого SQLite не проверяет внешние ключи и не удаляет товары вместе с заправкой
                statement.execute("PRAGMA foreign_keys = ON");
                statement.execute(CREATE_STATIONS);
                statement.execute(CREATE_FUELS);
                statement.execute(CREATE_PRODUCTS);
            }
            insertWarehouseProduct = connection.prepareStatement(INSERT_WAREHOUSE_PRODUCT);
            insertStationProduct = connection.prepareStatement(INSERT_STATION_PRODUCT);
            deleteWarehouseProduct = connection.prepareStatement(DELETE_WAREHOUSE_PRODUCT);
            selectWarehouseProducts = connection.prepareStatement(SELECT_WAREHOUSE_PRODUCTS);
            selectStationProducts = connection.prepareStatement(SELECT_STATION_PRODUCTS);
            selectAllProducts = connection.prepareStatement(SELECT_ALL_PRODUCTS);
            insertStation = connection.prepareStatement(INSERT_STATION);
            countStationsWithName = connection.prepareStatement(COUNT_STATIONS_WITH_NAME);
            insertFuel = connection.prepareStatement(INSERT_FUEL);
            deleteStation = connection.prepareStatement(DELETE_STATION);
            selectStationNames = connection.prepareStatement(SELECT_STATION_NAMES);
            selectFuels = connection.prepareStatement(SELECT_FUELS);
            selectProductsOfStation = connection.prepareStatement(SELECT_PRODUCTS_OF_STATION);
            countProductsOfStation = connection.prepareStatement(COUNT_PRODUCTS_OF_STATION);
            averagePriceOfStation = connection.prepareStatement(AVERAGE_PRICE_OF_STATION);
            selectExpired = connection.prepareStatement(SELECT_EXPIRED);
            deleteExpired = connection.prepareStatement(DELETE_EXPIRED);
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Товары

    // Добавляет товар на склад (общий список)
    public synchronized void addWarehouseProduct(Product product) {
        try {
            bindProduct(insertWarehouseProduct, product);
            insertWarehouseProduct.executeUpdate();
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Удаляет один товар со склада по названию; false, если такого на складе нет
    public synchronized boolean removeWarehouseProduct(String name) {
        try {
            deleteWarehouseProduct.setString(1, name);
            return deleteWarehouseProduct.executeUpdate() > 0;
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    public synchronized List<Product> warehouseProducts() {
        try {
            return queryProducts(selectWarehouseProducts);
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Все товары из базы: сначала со склада, потом с заправок (повторы не убираются)
    public synchronized List<Product> allProducts() {
        try {
            return queryProducts(selectAllProducts);
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    public synchronized List<Product> productsOnStations() {
        try {
            return queryProducts(selectStationProducts);
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Добавляет товар сразу на заправку с указанным названием
    public synchronized void addProductToStation(String stationName, Product product) {
        try {
            bindProduct(insertStationProduct, product);
            insertStationProduct.setString(5, stationName);
            if (insertStationProduct.executeUpdate() == 0) {
                throw new IllegalStateException("Заправка '" + stationName + "' не найдена.");
            }
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Заправки

    // Добавляет заправку вместе с её топливом и товарами; всё записывается одной транзакцией
    public synchronized void addStation(GasStation station) {
        inTransaction(() -> {
            countStationsWithName.setString(1, station.getName());
            if (count(countStationsWithName) > 0) {
                throw new IllegalStateException("Заправка с названием '" + station.getName() + "' уже есть.");
            }
            insertStation.setString(1, station.getName());
            insertStation.executeUpdate();
            for (Product fuel : station.getFuels()) {
                insertFuel.setString(1, fuel.getName());
                insertFuel.setDouble(2, fuel.getPrice());
                insertFuel.setString(3, station.getName());
                insertFuel.executeUpdate();
            }
            for (Product product : station.getProducts()) {
                bindProduct(insertStationProduct, product);
                insertStationProduct.setString(5, station.getName());
                insertStationProduct.executeUpdate();
            }
        });
    }

    // Удаляет заправку по названию вместе с её топливом и товарами; false, если такой нет
    public synchronized boolean removeStation(String name) {
        try {
            deleteStation.setString(1, name);
            return deleteStation.executeUpdate() > 0;
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Названия заправок в порядке добавления
    public synchronized List<String> stationNames() {
        try {
            return queryNames();
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Все заправки с топливом и товарами; данные читаются из базы в момент вызова
    public synchronized List<GasStation> stations() {
        try {
            List<GasStation> result = new ArrayList<>();
            for (String name : queryNames()) {
                result.add(new GasStation(name, fuelsOf(name), productsOf(name)));
            }
            return result;
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Сколько товаров сейчас на заправке
    public synchronized int stationProductCount(String stationName) {
        try {
            countProductsOfStation.setString(1, stationName);
            return count(countProductsOfStation);
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Средняя цена товаров на заправке; 0, если товаров нет
    public synchronized double stationAveragePrice(String stationName) {
        try {
            averagePriceOfStation.setString(1, stationName);
            try (ResultSet rs = averagePriceOfStation.executeQuery()) {
                rs.next();
                return rs.getDouble(1);
            }
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Срок годности

    // Удаляет товары с истёкшим сроком годности (со склада и с заправок) и возвращает их
    public synchronized List<ExpiredProduct> removeExpired(long nowMillis) {
        try {
            List<ExpiredProduct> expired = new ArrayList<>();
            selectExpired.setLong(1, nowMillis);
            try (ResultSet rs = selectExpired.executeQuery()) {
                while (rs.next()) {
                    expired.add(new ExpiredProduct(rs.getString(5), readProduct(rs)));
                }
            }
            if (!expired.isEmpty()) {
                deleteExpired.setLong(1, nowMillis);
                deleteExpired.executeUpdate();
            }
            return expired;
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Транзакции (ПЗ-8, задание 5)

    // Начинает транзакцию: пока она не завершена, изменения не видны другим подключениям
    public synchronized void beginTransaction() {
        try {
            connection.setAutoCommit(false);
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Фиксирует все изменения транзакции; после этого они видны всем подключениям
    public synchronized void commit() {
        try {
            connection.commit();
            connection.setAutoCommit(true);
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Отменяет все изменения транзакции: база возвращается к состоянию до beginTransaction()
    public synchronized void rollback() {
        try {
            connection.rollback();
            connection.setAutoCommit(true);
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Закрывает подключение; повторный вызов ничего не делает
    @Override
    public synchronized void close() {
        if (closed) {
            return;
        }
        closed = true;
        try {
            connection.close();
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    // Внутренние методы

    // Действие с несколькими запросами. Выполняется в одной транзакции: всё или ничего
    private interface SqlAction {
        void run() throws SQLException;
    }

    // Если транзакции ещё нет, создаём свою: при ошибке откатываем, при успехе фиксируем.
    // Если вызывающий код уже открыл транзакцию (beginTransaction), действие просто выполняется внутри неё.
    private void inTransaction(SqlAction action) {
        try {
            if (!connection.getAutoCommit()) {
                action.run();
                return;
            }
            connection.setAutoCommit(false);
            try {
                action.run();
                connection.commit();
            } catch (SQLException | RuntimeException e) {
                connection.rollback();
                throw e;
            } finally {
                connection.setAutoCommit(true);
            }
        } catch (SQLException e) {
            throw failure(e);
        }
    }

    private List<String> queryNames() throws SQLException {
        try (ResultSet rs = selectStationNames.executeQuery()) {
            List<String> names = new ArrayList<>();
            while (rs.next()) {
                names.add(rs.getString(1));
            }
            return names;
        }
    }

    private Product[] fuelsOf(String stationName) throws SQLException {
        selectFuels.setString(1, stationName);
        try (ResultSet rs = selectFuels.executeQuery()) {
            List<Product> fuels = new ArrayList<>();
            while (rs.next()) {
                fuels.add(new Product(rs.getString(1), rs.getDouble(2)));
            }
            return fuels.toArray(new Product[0]);
        }
    }

    private Product[] productsOf(String stationName) throws SQLException {
        selectProductsOfStation.setString(1, stationName);
        return queryProducts(selectProductsOfStation).toArray(new Product[0]);
    }

    private static List<Product> queryProducts(PreparedStatement statement) throws SQLException {
        try (ResultSet rs = statement.executeQuery()) {
            List<Product> products = new ArrayList<>();
            while (rs.next()) {
                products.add(readProduct(rs));
            }
            return products;
        }
    }

    private static int count(PreparedStatement statement) throws SQLException {
        try (ResultSet rs = statement.executeQuery()) {
            rs.next();
            return rs.getInt(1);
        }
    }

    // Заполняет параметры 1-4 (название, цена, срок годности, момент создания)
    private static void bindProduct(PreparedStatement statement, Product product) throws SQLException {
        statement.setString(1, product.getName());
        statement.setDouble(2, product.getPrice());
        statement.setInt(3, product.getShelfLifeSeconds());
        statement.setLong(4, product.getCreatedAtMillis());
    }

    // Читает товар из колонок 1-4 текущей строки результата
    private static Product readProduct(ResultSet rs) throws SQLException {
        return new Product(rs.getString(1), rs.getDouble(2), rs.getInt(3), rs.getLong(4));
    }

    private static IllegalStateException failure(SQLException e) {
        return new IllegalStateException("Ошибка базы данных: " + e.getMessage(), e);
    }
}
