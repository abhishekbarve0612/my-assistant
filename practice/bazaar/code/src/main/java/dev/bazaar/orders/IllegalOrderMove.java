package dev.bazaar.orders;

import dev.bazaar.common.RuleViolation;

public class IllegalOrderMove extends RuleViolation {

    public IllegalOrderMove(OrderStatus from, String move) {
        super("An order that is " + from + " can't be " + move);
    }
}
