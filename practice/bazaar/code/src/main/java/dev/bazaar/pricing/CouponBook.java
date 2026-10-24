package dev.bazaar.pricing;

import dev.bazaar.common.Money;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import org.springframework.stereotype.Component;

/**
 * The coupons the shop accepts, by code. Every coupon is capped at 30% of the subtotal by
 * wrapping it in CappedDiscount. An unknown code gives NoDiscount rather than null.
 */
@Component
public class CouponBook {

    static final int MAX_COUPON_PERCENT = 30;

    private final Map<String, DiscountPolicy> coupons = Map.of(
            "SAVE10", new CappedDiscount(new PercentOffCoupon("SAVE10", 10), MAX_COUPON_PERCENT),
            "FLAT200", new CappedDiscount(new FlatOffCoupon("FLAT200", Money.of(200), Money.of(1000)), MAX_COUPON_PERCENT),
            "MEGA50", new CappedDiscount(new PercentOffCoupon("MEGA50", 50), MAX_COUPON_PERCENT));

    /** Codes that can't be combined with anything after them in the chain. */
    private final Set<String> exclusive = Set.of("MEGA50");

    public DiscountPolicy find(String code) {
        if (code == null) {
            return NoDiscount.INSTANCE;
        }
        return coupons.getOrDefault(code.strip().toUpperCase(Locale.ROOT), NoDiscount.INSTANCE);
    }

    public boolean isExclusive(String code) {
        return code != null && exclusive.contains(code.strip().toUpperCase(Locale.ROOT));
    }
}
