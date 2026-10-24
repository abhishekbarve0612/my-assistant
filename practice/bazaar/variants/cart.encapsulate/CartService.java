package dev.bazaar.cart;

import dev.bazaar.catalog.CatalogService;
import dev.bazaar.catalog.Product;
import dev.bazaar.common.RuleViolation;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Service;

/** Carts in memory. This service does the cart's thinking for it. */
@Service
public class CartService {

    private final Map<Long, Cart> carts = new ConcurrentHashMap<>();
    private final CatalogService catalog;

    public CartService(CatalogService catalog) {
        this.catalog = catalog;
    }

    public Cart cartFor(Long userId) {
        return carts.computeIfAbsent(userId, Cart::new);
    }

    public Cart add(Long userId, Long productId, int quantity) {
        Product product = catalog.get(productId);
        Cart cart = cartFor(userId);
        for (int i = 0; i < cart.lines.size(); i++) {
            CartLine line = cart.lines.get(i);
            if (line.productId().equals(productId)) {
                int total = line.quantity() + quantity;
                if (total > 10) {
                    throw new RuleViolation("Quantity must be between 1 and 10");
                }
                cart.lines.set(i, new CartLine(productId, line.name(), line.unitPrice(), total));
                return cart;
            }
        }
        if (cart.lines.size() >= 20) {
            throw new RuleViolation("A cart holds at most 20 different products");
        }
        cart.lines.add(new CartLine(product.getId(), product.getName(), product.getPrice(), quantity));
        return cart;
    }

    public Cart changeQuantity(Long userId, Long productId, int quantity) {
        Cart cart = cartFor(userId);
        // Forgets the 1..10 rule, and quietly does nothing for a product that isn't there.
        cart.lines.replaceAll(l -> l.productId().equals(productId)
                ? new CartLine(l.productId(), l.name(), l.unitPrice(), quantity) : l);
        cart.lines.removeIf(l -> l.quantity() == 0);
        return cart;
    }

    public void clear(Long userId) {
        cartFor(userId).lines.clear();
    }
}
