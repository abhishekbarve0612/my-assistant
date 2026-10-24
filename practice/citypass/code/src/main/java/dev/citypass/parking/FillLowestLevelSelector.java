package dev.citypass.parking;

import java.util.Comparator;
import java.util.List;
import java.util.Optional;

/** Fills the ground level first, whatever the spot type, so upper levels can be closed at night. */
public final class FillLowestLevelSelector implements SpotSelector {

    @Override
    public Optional<Spot> choose(Vehicle vehicle, List<Spot> freeSpotsThatFit) {
        return freeSpotsThatFit.stream()
                .min(Comparator.comparingInt(Spot::level).thenComparingInt(Spot::distanceFromGate));
    }
}
