package dev.bazaar.pricing;

import dev.bazaar.common.Money;

/**
 * Decorator: wraps any DiscountPolicy and caps what it gives at a percent of the subtotal.
 * The wrapped policy doesn't know it's being capped, and the cap works for every kind of
 * coupon without changing any of them.
 */
public final class CappedDiscount implements DiscountPolicy {

    private final DiscountPolicy inner;
    private final int maxPercent;

    public CappedDiscount(DiscountPolicy inner, int maxPercent) {
        this.inner = inner;
        this.maxPercent = maxPercent;
    }

    @Override
    public Money discountFor(PricingContext context) {
        Money cap = context.subtotal().percent(maxPercent);
        return inner.discountFor(context).min(cap);
    }

    @Override
    public String label() {
        return inner.label();
    }
}
