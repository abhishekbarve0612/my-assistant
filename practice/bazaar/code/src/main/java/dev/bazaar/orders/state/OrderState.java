package dev.bazaar.orders.state;

import dev.bazaar.orders.OrderStatus;

/**
 * State pattern: each state knows which moves it allows and what comes next. A move that
 * isn't allowed throws IllegalOrderMove, so Order has no switch on its status.
 */
public interface OrderState {

    OrderStatus status();

    OrderState pay();

    OrderState ship();

    OrderState deliver();

    OrderState cancel();
}
