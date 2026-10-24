package dev.bazaar.cart;

import dev.bazaar.common.Money;
import dev.bazaar.common.RuleViolation;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * A shopper's cart. It keeps its own rules: nobody outside can put it in a bad state, because
 * the only way to change it is through these methods.
 * <ul>
 *   <li>a line holds 1 to {@value #MAX_QUANTITY} of a product</li>
 *   <li>a cart holds at most {@value #MAX_LINES} different products</li>
 *   <li>adding a product that's already there adds to its quantity</li>
 * </ul>
 */
public class Cart {

    public static final int MAX_QUANTITY = 10;
    public static final int MAX_LINES = 20;

    private final Long userId;
    private final Map<Long, CartLine> lines = new LinkedHashMap<>();

    public Cart(Long userId) {
        this.userId = userId;
    }

    public void add(Long productId, String name, Money unitPrice, int quantity) {
        CartLine existing = lines.get(productId);
        int newQuantity = (existing == null ? 0 : existing.quantity()) + quantity;
        checkQuantity(newQuantity);
        if (existing == null && lines.size() >= MAX_LINES) {
            throw new RuleViolation("A cart holds at most " + MAX_LINES + " different products");
        }
        lines.put(productId, existing == null
                ? new CartLine(productId, name, unitPrice, newQuantity)
                : existing.withQuantity(newQuantity));
    }

    public void changeQuantity(Long productId, int quantity) {
        CartLine existing = lines.get(productId);
        if (existing == null) {
            throw new RuleViolation("Product " + productId + " is not in the cart");
        }
        if (quantity == 0) {
            lines.remove(productId);
            return;
        }
        checkQuantity(quantity);
        lines.put(productId, existing.withQuantity(quantity));
    }

    public void remove(Long productId) {
        lines.remove(productId);
    }

    public void clear() {
        lines.clear();
    }

    public Money subtotal() {
        return lines.values().stream().map(CartLine::lineTotal).reduce(Money.ZERO, Money::plus);
    }

    public int itemCount() {
        return lines.values().stream().mapToInt(CartLine::quantity).sum();
    }

    public boolean isEmpty() {
        return lines.isEmpty();
    }

    /** A copy: changing the returned list can't change the cart. */
    public List<CartLine> lines() {
        return Collections.unmodifiableList(new ArrayList<>(lines.values()));
    }

    public Long userId() {
        return userId;
    }

    private static void checkQuantity(int quantity) {
        if (quantity < 1 || quantity > MAX_QUANTITY) {
            throw new RuleViolation("Quantity must be between 1 and " + MAX_QUANTITY);
        }
    }
}
