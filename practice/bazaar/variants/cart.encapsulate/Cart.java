package dev.bazaar.cart;

import dev.bazaar.common.Money;
import java.util.ArrayList;
import java.util.List;

/**
 * A shopper's cart, as a bag of public data. Anything can change it, so the rules (quantity
 * 1 to 10, at most 20 products, no duplicate lines) live wherever someone remembered them.
 */
public class Cart {

    public Long userId;
    public List<CartLine> lines = new ArrayList<>();

    public Cart(Long userId) {
        this.userId = userId;
    }

    public Long userId() {
        return userId;
    }

    public List<CartLine> lines() {
        return lines;
    }

    public Money subtotal() {
        return lines.stream().map(CartLine::lineTotal).reduce(Money.ZERO, Money::plus);
    }

    public int itemCount() {
        return lines.stream().mapToInt(CartLine::quantity).sum();
    }

    public boolean isEmpty() {
        return lines.isEmpty();
    }

    public void clear() {
        lines.clear();
    }
}
