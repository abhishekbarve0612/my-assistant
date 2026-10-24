package dev.bazaar.orders.state;

import dev.bazaar.orders.OrderStatus;

/** On its way. Too late to cancel. */
public final class ShippedState extends BaseState {

    @Override
    public OrderStatus status() {
        return OrderStatus.SHIPPED;
    }

    @Override
    public OrderState deliver() {
        return new DeliveredState();
    }
}
