package dev.bazaar.cart;

import dev.bazaar.common.Money;

/** One product in a cart, with the price it had when it was added. */
public record CartLine(Long productId, String name, Money unitPrice, int quantity) {

    public Money lineTotal() {
        return unitPrice.times(quantity);
    }

    CartLine withQuantity(int newQuantity) {
        return new CartLine(productId, name, unitPrice, newQuantity);
    }
}
