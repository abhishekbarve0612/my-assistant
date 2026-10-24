package dev.bazaar.pricing;

import dev.bazaar.common.Money;

/** A null object: "no coupon" behaves like any other policy, so callers need no null checks. */
public final class NoDiscount implements DiscountPolicy {

    public static final NoDiscount INSTANCE = new NoDiscount();

    private NoDiscount() {
    }

    @Override
    public Money discountFor(PricingContext context) {
        return Money.ZERO;
    }

    @Override
    public String label() {
        return "No discount";
    }
}
