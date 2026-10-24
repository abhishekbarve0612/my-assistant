package dev.bazaar.orders.state;

import dev.bazaar.orders.OrderStatus;

/** Paid, not yet shipped. It can still be cancelled (a refund would follow). */
public final class PaidState extends BaseState {

    @Override
    public OrderStatus status() {
        return OrderStatus.PAID;
    }

    @Override
    public OrderState ship() {
        return new ShippedState();
    }

    @Override
    public OrderState cancel() {
        return new CancelledState();
    }
}
