package dev.bazaar.pricing;

import dev.bazaar.common.Money;

/** Everything a discount rule may look at. couponCode may be null. */
public record PricingContext(Money subtotal, int itemCount, CustomerTier tier, String couponCode) {

    public boolean hasCoupon() {
        return couponCode != null && !couponCode.isBlank();
    }
}
