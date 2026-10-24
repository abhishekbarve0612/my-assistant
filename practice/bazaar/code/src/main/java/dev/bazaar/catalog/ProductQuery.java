package dev.bazaar.catalog;

import java.math.BigDecimal;

/** The filters a shopper can use. Any of them may be null, meaning "don't filter on this". */
public record ProductQuery(String text, Category category, BigDecimal minPrice, BigDecimal maxPrice) {
}
