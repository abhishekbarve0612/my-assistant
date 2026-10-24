package dev.bazaar.cache;

import java.math.BigDecimal;

public record ProductSummary(Long id, String name, BigDecimal price) {
}
