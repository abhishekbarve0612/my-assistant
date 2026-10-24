package dev.bazaar.pricing;

/** A site-wide sale, e.g. 5% off everything during a festival week. 0 means no sale. */
public final class SiteSaleStep extends DiscountStep {

    private final int percent;

    public SiteSaleStep(int percent) {
        this.percent = percent;
    }

    @Override
    protected void apply(PricingContext context, PriceTally tally) {
        if (percent > 0) {
            tally.take("Site sale (" + percent + "% off)", tally.total().percent(percent));
        }
    }
}
