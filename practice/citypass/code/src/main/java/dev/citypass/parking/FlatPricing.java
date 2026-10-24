package dev.citypass.parking;

import java.time.Duration;

/** One price per visit, however long. */
public final class FlatPricing implements PricingPolicy {

    private final long paisePerVisit;

    public FlatPricing(long paisePerVisit) {
        this.paisePerVisit = paisePerVisit;
    }

    @Override
    public long price(SpotType spotType, Duration stayed) {
        return paisePerVisit;
    }
}
