package dev.bazaar.orders.events;

public record OrderCancelled(String orderId, Long customerId, boolean wasPaid) {
}
