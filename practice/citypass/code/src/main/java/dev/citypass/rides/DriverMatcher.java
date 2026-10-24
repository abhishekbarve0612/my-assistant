package dev.citypass.rides;

import java.util.Collection;
import java.util.List;

/** Picks candidate drivers for a pickup point, best first. */
public interface DriverMatcher {

    List<Driver> candidates(Location pickup, Collection<Driver> drivers, int howMany);
}
