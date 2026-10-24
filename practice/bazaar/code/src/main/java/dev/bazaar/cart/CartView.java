package dev.bazaar.cart;

import java.math.BigDecimal;
import java.util.List;

public record CartView(Long userId, List<Line> lines, int itemCount, BigDecimal subtotal) {

    public record Line(Long productId, String name, BigDecimal unitPrice, int quantity) {
    }

    public static CartView of(Cart cart) {
        List<Line> lines = cart.lines().stream()
                .map(l -> new Line(l.productId(), l.name(), l.unitPrice().amount(), l.quantity()))
                .toList();
        return new CartView(cart.userId(), lines, cart.itemCount(), cart.subtotal().amount());
    }
}
