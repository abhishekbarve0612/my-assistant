package dev.bazaar.catalog;

import dev.bazaar.common.Money;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

/** A few products so the app has something to show when it starts. */
@Component
@Order(1)
public class SampleProducts implements ApplicationRunner {

    private final ProductRepository products;

    public SampleProducts(ProductRepository products) {
        this.products = products;
    }

    @Override
    public void run(ApplicationArguments args) {
        if (products.count() > 0) {
            return;
        }
        products.save(new Product("BK-001", "Designing Data-Intensive Applications", Category.BOOKS, Money.of("1899")));
        products.save(new Product("BK-002", "Effective Java", Category.BOOKS, Money.of("1299")));
        products.save(new Product("EL-001", "Mechanical keyboard", Category.ELECTRONICS, Money.of("4499")));
        products.save(new Product("EL-002", "USB-C hub", Category.ELECTRONICS, Money.of("1599")));
        products.save(new Product("HM-001", "Desk lamp", Category.HOME, Money.of("899")));
        products.save(new Product("TY-001", "Rubik's cube", Category.TOYS, Money.of("349")));
    }
}
