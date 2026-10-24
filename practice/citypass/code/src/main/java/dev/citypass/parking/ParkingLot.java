package dev.citypass.parking;

import java.time.Clock;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;

/**
 * The lot: spots, the tickets of vehicles inside, and two strategies (how to pick a spot and
 * how to price a stay). park() and leave() are synchronized so two gates can't hand out the
 * same spot.
 */
public final class ParkingLot {

    private final List<Spot> spots;
    private final SpotSelector selector;
    private final PricingPolicy pricing;
    private final Clock clock;
    private final Map<String, Ticket> open = new ConcurrentHashMap<>();
    private final Map<String, Spot> spotsById = new ConcurrentHashMap<>();
    private final AtomicLong ticketNumbers = new AtomicLong();

    public ParkingLot(List<Spot> spots, SpotSelector selector, PricingPolicy pricing, Clock clock) {
        this.spots = List.copyOf(spots);
        this.selector = selector;
        this.pricing = pricing;
        this.clock = clock;
        this.spots.forEach(s -> spotsById.put(s.id(), s));
    }

    /** A ticket, or empty when nothing that fits is free. A vehicle already inside is refused. */
    public synchronized Optional<Ticket> park(Vehicle vehicle) {
        boolean inside = open.values().stream().anyMatch(t -> t.vehicle().plate().equals(vehicle.plate()));
        if (inside) {
            throw new IllegalStateException(vehicle.plate() + " is already parked");
        }
        List<SpotType> fits = Arrays.asList(vehicle.type().fits());
        List<Spot> candidates = new ArrayList<>();
        for (Spot spot : spots) {
            if (spot.isFree() && fits.contains(spot.type())) {
                candidates.add(spot);
            }
        }
        Optional<Spot> chosen = selector.choose(vehicle, candidates);
        if (chosen.isEmpty()) {
            return Optional.empty();
        }
        Spot spot = chosen.get();
        spot.occupy(vehicle);
        Ticket ticket = new Ticket("T" + ticketNumbers.incrementAndGet(), vehicle, spot.id(), spot.type(), clock.instant());
        open.put(ticket.id(), ticket);
        return Optional.of(ticket);
    }

    public synchronized Receipt leave(String ticketId) {
        Ticket ticket = open.remove(ticketId);
        if (ticket == null) {
            throw new IllegalArgumentException("no open ticket " + ticketId);
        }
        spotsById.get(ticket.spotId()).free();
        Duration stayed = Duration.between(ticket.entry(), clock.instant());
        return new Receipt(ticket, stayed, pricing.price(ticket.spotType(), stayed));
    }

    public long freeSpots(SpotType type) {
        return spots.stream().filter(s -> s.type() == type && s.isFree()).count();
    }
}
