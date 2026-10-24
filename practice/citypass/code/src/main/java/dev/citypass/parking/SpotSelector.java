package dev.citypass.parking;

import java.util.List;
import java.util.Optional;

/**
 * Strategy: how to choose a spot for a vehicle among the free ones that fit. The lot asks a
 * selector and never decides itself, so the rule can change without touching ParkingLot.
 */
public interface SpotSelector {

    Optional<Spot> choose(Vehicle vehicle, List<Spot> freeSpotsThatFit);
}
