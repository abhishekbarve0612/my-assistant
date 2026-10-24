package dev.bazaar.pricing;

/** Applies the shopper's coupon, if any. An exclusive coupon stops the chain here. */
public final class CouponStep extends DiscountStep {

    private final CouponBook coupons;

    public CouponStep(CouponBook coupons) {
        this.coupons = coupons;
    }

    @Override
    protected void apply(PricingContext context, PriceTally tally) {
        if (!context.hasCoupon()) {
            return;
        }
        DiscountPolicy coupon = coupons.find(context.couponCode());
        PricingContext onWhatsLeft = new PricingContext(
                tally.total(), context.itemCount(), context.tier(), context.couponCode());
        tally.take(coupon.label(), coupon.discountFor(onWhatsLeft));
        if (coupons.isExclusive(context.couponCode())) {
            tally.stop();
        }
    }
}
