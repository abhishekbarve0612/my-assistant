package dev.bazaar.pricing;

import dev.bazaar.common.Money;

/** "SAVE10": a percent off the whole subtotal. */
public final class PercentOffCoupon implements DiscountPolicy {

    private final String code;
    private final int percent;

    public PercentOffCoupon(String code, int percent) {
        if (percent <= 0 || percent >= 100) {
            throw new IllegalArgumentException("percent must be between 1 and 99");
        }
        this.code = code;
        this.percent = percent;
    }

    @Override
    public Money discountFor(PricingContext context) {
        return context.subtotal().percent(percent);
    }

    @Override
    public String label() {
        return code + " (" + percent + "% off)";
    }
}
