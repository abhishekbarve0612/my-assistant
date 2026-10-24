package dev.citypass.parking;

import java.time.Duration;

/** Strategy: what a stay costs, in paise. */
public interface PricingPolicy {

    long price(SpotType spotType, Duration stayed);
}
