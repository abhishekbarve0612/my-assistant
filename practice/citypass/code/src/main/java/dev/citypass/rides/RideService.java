package dev.citypass.rides;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;

/** Takes a ride request, finds the nearest free driver and prices the trip. */
public final class RideService {

    private final Map<String, Driver> drivers = new ConcurrentHashMap<>();
    private final DriverMatcher matcher;
    private final FareCalculator fares;
    private final AtomicInteger waiting = new AtomicInteger();

    public RideService(DriverMatcher matcher, FareCalculator fares) {
        this.matcher = matcher;
        this.fares = fares;
    }

    public void addDriver(Driver driver) {
        drivers.put(driver.id(), driver);
    }

    public synchronized Optional<Ride> request(RideRequest request) {
        waiting.incrementAndGet();
        try {
            List<Driver> nearest = matcher.candidates(request.pickup(), drivers.values(), 1);
            if (nearest.isEmpty()) {
                return Optional.empty();
            }
            Driver driver = nearest.get(0);
            int free = (int) drivers.values().stream().filter(Driver::isAvailable).count();
            long fare = fares.fare(request.pickup().distanceTo(request.dropoff()), waiting.get(), free);
            driver.assign();
            double pickupKm = driver.location().distanceTo(request.pickup());
            return Optional.of(new Ride("R-" + UUID.randomUUID(), request, driver, pickupKm, fare));
        } finally {
            waiting.decrementAndGet();
        }
    }

    public void finish(Ride ride) {
        ride.driver().moveTo(ride.request().dropoff());
        ride.driver().release();
    }
}
