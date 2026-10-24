package dev.bazaar.orders.state;

import dev.bazaar.orders.OrderStatus;

/** Waiting for payment. It can be paid or cancelled. */
public final class PlacedState extends BaseState {

    @Override
    public OrderStatus status() {
        return OrderStatus.PLACED;
    }

    @Override
    public OrderState pay() {
        return new PaidState();
    }

    @Override
    public OrderState cancel() {
        return new CancelledState();
    }
}
