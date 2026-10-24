package dev.bazaar.pricing;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/** Prices a cart: site sale, then the coupon, then loyalty, in that order. */
@Service
public class PricingService {

    private final int siteSalePercent;

    // TODO(step 4): once coupons are strategies, this service needs whatever holds them.
    public PricingService(@Value("${bazaar.site-sale-percent:0}") int siteSalePercent) {
        this.siteSalePercent = siteSalePercent;
    }

    public Quote quote(PricingContext context) {
        DiscountStep first = new SiteSaleStep(siteSalePercent);
        first.then(new CouponStep()).then(new LoyaltyStep());
        PriceTally tally = new PriceTally(context.subtotal());
        first.handle(context, tally);
        return tally.toQuote();
    }
}
