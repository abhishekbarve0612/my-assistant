package dev.bazaar.inventory;

import dev.bazaar.common.RuleViolation;

public class OutOfStockException extends RuleViolation {

    public OutOfStockException(Long productId, int wanted, int available) {
        super("Product " + productId + ": wanted " + wanted + ", only " + available + " left");
    }
}
