package dev.bazaar.orders.state;

import dev.bazaar.orders.OrderStatus;

/** Done. No moves left. */
public final class DeliveredState extends BaseState {

    @Override
    public OrderStatus status() {
        return OrderStatus.DELIVERED;
    }
}
