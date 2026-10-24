package dev.bazaar.orders.state;

import dev.bazaar.orders.OrderStatus;

/** Cancelled. No moves left. */
public final class CancelledState extends BaseState {

    @Override
    public OrderStatus status() {
        return OrderStatus.CANCELLED;
    }
}
