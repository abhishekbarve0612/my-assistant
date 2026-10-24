package dev.bazaar.orders;

/** The name of an order's state, for showing and storing. The behaviour lives in state/. */
public enum OrderStatus {
    PLACED,
    PAID,
    SHIPPED,
    DELIVERED,
    CANCELLED
}
