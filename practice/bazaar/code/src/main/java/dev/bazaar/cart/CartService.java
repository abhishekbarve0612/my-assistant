package dev.bazaar.cart;

import dev.bazaar.catalog.CatalogService;
import dev.bazaar.catalog.Product;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Service;

/**
 * Carts are kept in memory, one per user. The service finds or creates the cart and looks up
 * products; the cart itself decides what's allowed.
 */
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
        cart.add(product.getId(), product.getName(), product.getPrice(), quantity);
        return cart;
    }

    public Cart changeQuantity(Long userId, Long productId, int quantity) {
        Cart cart = cartFor(userId);
        cart.changeQuantity(productId, quantity);
        return cart;
    }

    public void clear(Long userId) {
        cartFor(userId).clear();
    }
}
