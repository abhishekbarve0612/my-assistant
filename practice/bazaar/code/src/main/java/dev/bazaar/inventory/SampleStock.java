package dev.bazaar.inventory;

import dev.bazaar.catalog.ProductRepository;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

/** Puts five of every sample product in stock once the catalog is loaded. */
@Component
@Order(2)
public class SampleStock implements ApplicationRunner {

    private final ProductRepository products;
    private final InventoryService inventory;

    public SampleStock(ProductRepository products, InventoryService inventory) {
        this.products = products;
        this.inventory = inventory;
    }

    @Override
    public void run(ApplicationArguments args) {
        products.findAll().forEach(p -> inventory.restock(p.getId(), 5));
    }
}
