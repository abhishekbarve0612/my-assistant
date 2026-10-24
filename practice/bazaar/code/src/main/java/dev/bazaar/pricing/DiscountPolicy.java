package dev.bazaar.pricing;

import dev.bazaar.common.Money;

/**
 * Strategy: one way of working out a discount. Callers hold a DiscountPolicy and never ask
 * which kind it is, so a new kind of coupon is a new class, not a new branch somewhere.
 */
public interface DiscountPolicy {

    /** How much comes off. Zero when the rule doesn't apply; never more than the subtotal. */
    Money discountFor(PricingContext context);

    /** The label shown on the receipt. */
    String label();
}
