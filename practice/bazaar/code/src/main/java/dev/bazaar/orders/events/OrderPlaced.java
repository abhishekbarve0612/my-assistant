package dev.bazaar.orders.events;

import java.math.BigDecimal;

/** Published after an order is saved. Listeners must not change the order. */
public record OrderPlaced(String orderId, Long customerId, BigDecimal total) {
}
