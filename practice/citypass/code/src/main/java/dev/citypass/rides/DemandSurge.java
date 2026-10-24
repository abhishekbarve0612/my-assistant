package dev.citypass.rides;

/**
 * Surge from the ratio of waiting riders to free drivers: no surge up to 1 rider per driver,
 * then +0.25x for each extra rider per driver, capped at 2.5x. No drivers means the cap.
 */
public final class DemandSurge implements SurgePolicy {

    private static final double CAP = 2.5;

    @Override
    public double multiplier(int waitingRiders, int availableDrivers) {
        if (availableDrivers == 0) {
            return waitingRiders == 0 ? 1.0 : CAP;
        }
        double ratio = (double) waitingRiders / availableDrivers;
        if (ratio <= 1.0) {
            return 1.0;
        }
        return Math.min(CAP, 1.0 + (ratio - 1.0) * 0.25);
    }
}
