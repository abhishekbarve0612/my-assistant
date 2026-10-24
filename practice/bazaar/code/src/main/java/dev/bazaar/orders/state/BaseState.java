package dev.bazaar.orders.state;

import dev.bazaar.orders.IllegalOrderMove;

/** Refuses every move; each state overrides only the moves it allows. */
abstract class BaseState implements OrderState {

    @Override
    public OrderState pay() {
        throw new IllegalOrderMove(status(), "paid");
    }

    @Override
    public OrderState ship() {
        throw new IllegalOrderMove(status(), "shipped");
    }

    @Override
    public OrderState deliver() {
        throw new IllegalOrderMove(status(), "delivered");
    }

    @Override
    public OrderState cancel() {
        throw new IllegalOrderMove(status(), "cancelled");
    }
}
