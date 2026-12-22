package ru.mirea.emelyanov;

import java.io.Serializable;
import java.util.Objects;

// Товар: название, цена и срок годности
public class Product implements IDrawable, Serializable {

    private static final long serialVersionUID = 1L;

    // срок годности 0 секунд означает, что товар не истекает (например, топливо)
    public static final int NO_SHELF_LIFE = 0;

    private String name;          // название товара
    private double price;         // цена в рублях
    private int shelfLifeSeconds; // срок годности в секундах
    private long createdAtMillis; // момент добавления товара (в миллисекундах)

    // Конструктор, в котором все свойства задаются явно
    public Product(String name, double price, int shelfLifeSeconds, long createdAtMillis) {
        if (shelfLifeSeconds < 0) {
            throw new IllegalArgumentException("Срок годности не может быть отрицательным");
        }
        this.name = name;
        this.price = price;
        this.shelfLifeSeconds = shelfLifeSeconds;
        this.createdAtMillis = createdAtMillis;
    }

    // Товар без срока годности, добавленный сейчас
    public Product(String name, double price) {
        this(name, price, NO_SHELF_LIFE, System.currentTimeMillis());
    }

    // Товар со сроком годности, добавленный сейчас
    public Product(String name, double price, int shelfLifeSeconds) {
        this(name, price, shelfLifeSeconds, System.currentTimeMillis());
    }

    // Конструктор со значениями по умолчанию
    public Product() {
        this("Без названия", 0);
    }

    public String getName() {
        return name;
    }

    public double getPrice() {
        return price;
    }

    public int getShelfLifeSeconds() {
        return shelfLifeSeconds;
    }

    public long getCreatedAtMillis() {
        return createdAtMillis;
    }

    // Есть ли у товара срок годности
    public boolean hasShelfLife() {
        return shelfLifeSeconds > 0;
    }

    // Истёк ли срок годности к моменту nowMillis
    public boolean isExpired(long nowMillis) {
        return hasShelfLife() && nowMillis >= createdAtMillis + shelfLifeSeconds * 1000L;
    }

    // Строка с названием и ценой, например: "Вода - 50.0 руб."
    // Если срок годности задан, он тоже показывается: "Вода - 50.0 руб., срок годности: 60 с."
    @Override
    public String toString() {
        String text = name + " - " + price + " руб.";
        if (hasShelfLife()) {
            text = text + ", срок годности: " + shelfLifeSeconds + " с.";
        }
        return text;
    }

    // Товары равны, если у них одинаковые название и цена
    @Override
    public boolean equals(Object obj) {
        // это один и тот же объект
        if (this == obj) {
            return true;
        }
        // obj не является товаром (или равен null)
        if (!(obj instanceof Product)) {
            return false;
        }
        Product other = (Product) obj;
        // Objects.equals сравнивает строки и не ломается, если какая-то из них null
        return Objects.equals(name, other.name) && price == other.price;
    }

    // Если переопределили equals, нужно переопределить и hashCode:
    // у равных объектов hashCode должен быть одинаковым
    @Override
    public int hashCode() {
        return Objects.hash(name, price);
    }

    // Задание 7. "Рисуем" товар: выводим тип объекта и его свойства
    @Override
    public void draw() {
        System.out.println("Товар: " + toString());
    }
}
