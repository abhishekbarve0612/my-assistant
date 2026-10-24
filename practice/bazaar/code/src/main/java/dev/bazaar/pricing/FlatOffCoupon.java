package dev.bazaar.pricing;

import dev.bazaar.common.Money;

/** "FLAT200": a fixed amount off, only when the subtotal reaches a minimum. */
public final class FlatOffCoupon implements DiscountPolicy {

    private final String code;
    private final Money amount;
    private final Money minimumSubtotal;

    public FlatOffCoupon(String code, Money amount, Money minimumSubtotal) {
        this.code = code;
        this.amount = amount;
        this.minimumSubtotal = minimumSubtotal;
    }

    @Override
    public Money discountFor(PricingContext context) {
        if (context.subtotal().compareTo(minimumSubtotal) < 0) {
            return Money.ZERO;
        }
        return amount.min(context.subtotal());
    }

    @Override
    public String label() {
        return code + " (" + amount + " off over " + minimumSubtotal + ")";
    }
}
