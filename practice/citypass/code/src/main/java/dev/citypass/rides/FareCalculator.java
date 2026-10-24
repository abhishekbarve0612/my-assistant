package dev.citypass.rides;

/** Base fare plus a rate per km, times the surge. Rounded to whole rupees. */
public final class FareCalculator {

    private final long basePaise;
    private final long paisePerKm;
    private final SurgePolicy surge;

    public FareCalculator(long basePaise, long paisePerKm, SurgePolicy surge) {
        this.basePaise = basePaise;
        this.paisePerKm = paisePerKm;
        this.surge = surge;
    }

    public long fare(double tripKm, int waitingRiders, int availableDrivers) {
        double raw = (basePaise + tripKm * paisePerKm) * surge.multiplier(waitingRiders, availableDrivers);
        return Math.round(raw / 100.0) * 100;
    }
}
