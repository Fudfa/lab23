package ru.mirea.emelyanov;

import java.io.Serializable;
import java.util.Arrays;
import java.util.Objects;

// Автозаправка: название, цены на топливо и товары в магазине
public class GasStation implements IDrawable, Serializable {

    private static final long serialVersionUID = 1L;

    private String name;        // название заправки
    private Product[] fuels;    // виды топлива с ценами за литр
    private Product[] products; // товары в магазине на заправке

    // Конструктор, в котором все свойства задаются явно
    public GasStation(String name, Product[] fuels, Product[] products) {
        this.name = name;
        this.fuels = fuels;
        this.products = products;
    }

    // Конструктор со значениями по умолчанию: заправка без топлива и без товаров
    public GasStation() {
        this.name = "Без названия";
        this.fuels = new Product[0];
        this.products = new Product[0];
    }

    public String getName() {
        return name;
    }

    public Product[] getFuels() {
        return fuels;
    }

    // Возвращает список всех товаров на заправке (доп. задание 1)
    public synchronized Product[] getProducts() {
        return products;
    }

    // Arrays.toString превращает массив в строку вида [элемент1, элемент2]
    @Override
    public String toString() {
        return name + ", топливо: " + Arrays.toString(fuels)
                + ", товары: " + Arrays.toString(products);
    }

    // Заправки равны, если у них одинаковые название, топливо и товары
    @Override
    public boolean equals(Object obj) {
        // это один и тот же объект
        if (this == obj) {
            return true;
        }
        // obj не является заправкой (или равен null)
        if (!(obj instanceof GasStation)) {
            return false;
        }
        GasStation other = (GasStation) obj;
        // Arrays.equals сравнивает массивы поэлементно с помощью equals товаров
        return Objects.equals(name, other.name)
                && Arrays.equals(fuels, other.fuels)
                && Arrays.equals(products, other.products);
    }

    // Для массивов берём Arrays.hashCode, чтобы учитывались их элементы
    @Override
    public int hashCode() {
        return Objects.hash(name, Arrays.hashCode(fuels), Arrays.hashCode(products));
    }

    // Средняя стоимость бензина на заправке
    public double cost() {
        // если топлива нет, то и делить не на что
        if (fuels.length == 0) {
            return 0;
        }
        double sum = 0;
        for (Product fuel : fuels) {
            sum = sum + fuel.getPrice();
        }
        return sum / fuels.length;
    }

    // Задание 7. "Рисуем" заправку: выводим тип объекта и его свойства
    @Override
    public void draw() {
        System.out.println("Автозаправка: " + toString());
    }

    // Доп. задание 3. Проверяет, есть ли товар на заправке
    public boolean hasProduct(Product product) {
        for (Product item : products) {
            // товары сравниваем через equals, а не через ==
            if (item.equals(product)) {
                return true;
            }
        }
        return false;
    }

    // Средняя цена товаров в ассортименте (без топлива); 0, если товаров нет
    public double averageProductPrice() {
        Product[] items = getProducts();
        if (items.length == 0) {
            return 0;
        }
        double sum = 0;
        for (Product product : items) {
            sum = sum + product.getPrice();
        }
        return sum / items.length;
    }
}
