package dev.bazaar.pricing;

import dev.bazaar.common.Money;
import java.util.Locale;

/**
 * Applies the shopper's coupon, if any. Every coupon is a branch here: adding one means
 * editing this method, and the 30% cap has to be remembered in every branch.
 */
public final class CouponStep extends DiscountStep {

    @Override
    protected void apply(PricingContext context, PriceTally tally) {
        if (!context.hasCoupon()) {
            return;
        }
        String code = context.couponCode().strip().toUpperCase(Locale.ROOT);
        Money left = tally.total();
        Money cap = left.percent(30);
        if (code.equals("SAVE10")) {
            tally.take("SAVE10 (10% off)", left.percent(10).min(cap));
        } else if (code.equals("FLAT200")) {
            if (left.compareTo(Money.of(1000)) >= 0) {
                tally.take("FLAT200 (₹200.00 off over ₹1000.00)", Money.of(200).min(left).min(cap));
            }
        } else if (code.equals("MEGA50")) {
            tally.take("MEGA50 (50% off)", left.percent(50).min(cap));
            tally.stop();
        }
        // an unknown code does nothing
    }
}
