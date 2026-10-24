package dev.bazaar.catalog;

import java.math.BigDecimal;
import org.springframework.data.jpa.domain.Specification;

/**
 * Small filters that combine with and(): the Specification pattern. Each method answers one
 * question about a product; the service decides which ones apply.
 */
public final class ProductSpecs {

    private ProductSpecs() {
    }

    public static Specification<Product> nameContains(String text) {
        return (root, query, cb) -> cb.like(cb.lower(root.get("name")), "%" + text.toLowerCase() + "%");
    }

    public static Specification<Product> inCategory(Category category) {
        return (root, query, cb) -> cb.equal(root.get("category"), category);
    }

    public static Specification<Product> priceAtLeast(BigDecimal min) {
        return (root, query, cb) -> cb.greaterThanOrEqualTo(root.get("price"), min);
    }

    public static Specification<Product> priceAtMost(BigDecimal max) {
        return (root, query, cb) -> cb.lessThanOrEqualTo(root.get("price"), max);
    }
}
