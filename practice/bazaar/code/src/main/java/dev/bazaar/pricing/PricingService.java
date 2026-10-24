package dev.bazaar.pricing;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/** Prices a cart: site sale, then the coupon, then loyalty, in that order. */
@Service
public class PricingService {

    private final CouponBook coupons;
    private final int siteSalePercent;

    public PricingService(CouponBook coupons, @Value("${bazaar.site-sale-percent:0}") int siteSalePercent) {
        this.coupons = coupons;
        this.siteSalePercent = siteSalePercent;
    }

    public Quote quote(PricingContext context) {
        DiscountStep first = new SiteSaleStep(siteSalePercent);
        first.then(new CouponStep(coupons)).then(new LoyaltyStep());
        PriceTally tally = new PriceTally(context.subtotal());
        first.handle(context, tally);
        return tally.toQuote();
    }
}
