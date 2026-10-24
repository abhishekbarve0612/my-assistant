package dev.bazaar.orders.events;

public record OrderShipped(String orderId, Long customerId, String shippingAddress) {
}
