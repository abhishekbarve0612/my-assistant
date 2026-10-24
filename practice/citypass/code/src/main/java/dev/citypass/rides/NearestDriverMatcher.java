package dev.citypass.rides;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.PriorityQueue;

/**
 * The k nearest available drivers within a radius. A max-heap of size k keeps the k closest
 * seen so far: O(n log k) instead of sorting everyone, which matters with thousands of
 * drivers and k = 3.
 */
public final class NearestDriverMatcher implements DriverMatcher {

    private final double maxKm;

    public NearestDriverMatcher(double maxKm) {
        this.maxKm = maxKm;
    }

    @Override
    public List<Driver> candidates(Location pickup, Collection<Driver> drivers, int howMany) {
        Comparator<Driver> byDistance = Comparator.comparingDouble(d -> d.location().distanceTo(pickup));
        PriorityQueue<Driver> farthestOnTop = new PriorityQueue<>(byDistance.reversed());
        for (Driver driver : drivers) {
            if (!driver.isAvailable() || driver.location().distanceTo(pickup) > maxKm) {
                continue;
            }
            farthestOnTop.offer(driver);
            if (farthestOnTop.size() > howMany) {
                farthestOnTop.poll();
            }
        }
        List<Driver> nearest = new ArrayList<>(farthestOnTop);
        nearest.sort(byDistance);
        return Collections.unmodifiableList(nearest);
    }
}
