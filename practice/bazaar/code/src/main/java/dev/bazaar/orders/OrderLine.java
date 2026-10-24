package dev.bazaar.orders;

import dev.bazaar.common.Money;

public record OrderLine(Long productId, String name, Money unitPrice, int quantity) {

    public OrderLine {
        if (quantity < 1) {
            throw new IllegalArgumentException("quantity must be at least 1");
        }
    }

    public Money lineTotal() {
        return unitPrice.times(quantity);
    }
}
