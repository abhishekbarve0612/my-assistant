package dev.citypass.parking;

import java.util.Arrays;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;

/**
 * Prefers the vehicle's best-fitting spot type, then the spot nearest the gate. A car takes a
 * compact spot before a large one, so vans still find room.
 */
public final class NearestSpotSelector implements SpotSelector {

    @Override
    public Optional<Spot> choose(Vehicle vehicle, List<Spot> freeSpotsThatFit) {
        List<SpotType> preference = Arrays.asList(vehicle.type().fits());
        return freeSpotsThatFit.stream()
                .min(Comparator.<Spot>comparingInt(s -> preference.indexOf(s.type()))
                        .thenComparingInt(Spot::level)
                        .thenComparingInt(Spot::distanceFromGate));
    }
}
