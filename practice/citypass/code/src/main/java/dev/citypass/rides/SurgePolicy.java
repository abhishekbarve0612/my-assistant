package dev.citypass.rides;

/** Strategy: how much to multiply the fare by right now. 1.0 means no surge. */
public interface SurgePolicy {

    double multiplier(int waitingRiders, int availableDrivers);
}
