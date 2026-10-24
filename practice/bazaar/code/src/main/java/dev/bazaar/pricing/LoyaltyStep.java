package dev.bazaar.pricing;

/** Silver and gold customers get a little extra off what's left. */
public final class LoyaltyStep extends DiscountStep {

    @Override
    protected void apply(PricingContext context, PriceTally tally) {
        int percent = context.tier().loyaltyPercent();
        if (percent > 0) {
            tally.take(context.tier() + " member (" + percent + "% off)", tally.total().percent(percent));
        }
    }
}
