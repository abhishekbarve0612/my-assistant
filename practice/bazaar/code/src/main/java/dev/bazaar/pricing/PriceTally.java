package dev.bazaar.pricing;

import dev.bazaar.common.Money;
import java.util.ArrayList;
import java.util.List;

/** The running total as it passes down the discount chain. */
public final class PriceTally {

    private final Money subtotal;
    private Money total;
    private final List<AppliedDiscount> applied = new ArrayList<>();
    private boolean stopped;

    public PriceTally(Money subtotal) {
        this.subtotal = subtotal;
        this.total = subtotal;
    }

    /** Takes off what it can; a discount never pushes the total below zero. */
    public void take(String label, Money amount) {
        Money actual = amount.min(total);
        if (actual.compareTo(Money.ZERO) > 0) {
            total = total.minus(actual);
            applied.add(new AppliedDiscount(label, actual));
        }
    }

    /** Nothing after this step may add a discount. */
    public void stop() {
        stopped = true;
    }

    public boolean isStopped() {
        return stopped;
    }

    public Money total() {
        return total;
    }

    public Quote toQuote() {
        return new Quote(subtotal, List.copyOf(applied), total);
    }
}
