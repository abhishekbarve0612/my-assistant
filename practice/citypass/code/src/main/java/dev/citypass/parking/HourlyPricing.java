package dev.citypass.parking;

import java.time.Duration;
import java.util.EnumMap;
import java.util.Map;

/**
 * Charges per started hour, with a rate per spot type and a free first 15 minutes. 61 minutes
 * is two hours. A missing rate is a setup mistake, so it fails loudly.
 */
public final class HourlyPricing implements PricingPolicy {

    private static final Duration GRACE = Duration.ofMinutes(15);
    private final Map<SpotType, Long> paisePerHour;

    public HourlyPricing(Map<SpotType, Long> paisePerHour) {
        this.paisePerHour = new EnumMap<>(paisePerHour);
    }

    @Override
    public long price(SpotType spotType, Duration stayed) {
        if (stayed.compareTo(GRACE) <= 0) {
            return 0;
        }
        Long rate = paisePerHour.get(spotType);
        if (rate == null) {
            throw new IllegalStateException("no hourly rate for " + spotType);
        }
        long minutes = stayed.toMinutes();
        long startedHours = (minutes + 59) / 60;
        return startedHours * rate;
    }
}
