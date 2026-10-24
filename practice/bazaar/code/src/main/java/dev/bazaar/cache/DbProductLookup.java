package dev.bazaar.cache;

import dev.bazaar.catalog.ProductRepository;
import java.util.Optional;
import org.springframework.stereotype.Component;

/** The real lookup: one database read per call. */
@Component
public class DbProductLookup implements ProductLookup {

    private final ProductRepository products;

    public DbProductLookup(ProductRepository products) {
        this.products = products;
    }

    @Override
    public Optional<ProductSummary> find(Long id) {
        return products.findById(id).map(p -> new ProductSummary(p.getId(), p.getName(), p.getPrice().amount()));
    }
}
