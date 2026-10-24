package dev.bazaar.catalog;

import java.math.BigDecimal;

public record ProductResponse(Long id, String sku, String name, Category category, BigDecimal price) {

    public static ProductResponse from(Product product) {
        return new ProductResponse(product.getId(), product.getSku(), product.getName(),
                product.getCategory(), product.getPrice().amount());
    }
}
