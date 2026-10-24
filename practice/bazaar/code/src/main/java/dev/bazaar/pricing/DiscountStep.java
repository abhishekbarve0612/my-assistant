package dev.bazaar.pricing;

/**
 * Chain of Responsibility: each step looks at the order, may take something off, and passes
 * the tally on. A step can also stop the chain (an exclusive coupon). The order of steps is
 * decided in one place, {@link PricingService}.
 */
public abstract class DiscountStep {

    private DiscountStep next;

    /** Links the next step and returns it, so a chain reads a.then(b).then(c). */
    public DiscountStep then(DiscountStep next) {
        this.next = next;
        return next;
    }

    public final void handle(PricingContext context, PriceTally tally) {
        apply(context, tally);
        if (next != null && !tally.isStopped()) {
            next.handle(context, tally);
        }
    }

    protected abstract void apply(PricingContext context, PriceTally tally);
}
