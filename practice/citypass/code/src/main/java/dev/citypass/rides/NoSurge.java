package dev.citypass.rides;

public final class NoSurge implements SurgePolicy {

    @Override
    public double multiplier(int waitingRiders, int availableDrivers) {
        return 1.0;
    }
}
