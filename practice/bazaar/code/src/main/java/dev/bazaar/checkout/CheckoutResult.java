package dev.bazaar.checkout;

import dev.bazaar.orders.OrderStatus;
import java.math.BigDecimal;
import java.util.List;

public record CheckoutResult(
        String orderId,
        OrderStatus status,
        BigDecimal subtotal,
        List<DiscountLine> discounts,
        BigDecimal total,
        String paymentReference,
        String message) {

    /** One discount as the client sees it. */
    public record DiscountLine(String label, BigDecimal amount) {
    }
}
