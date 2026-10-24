package dev.citypass.shows;

import java.time.Clock;
import java.time.Duration;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

/**
 * Seat booking in two steps: hold seats for a few minutes, then confirm. It works when one
 * person books at a time. With two people on the same show at once it can sell a seat twice,
 * and a hold that fails half way keeps the seats it already grabbed.
 */
public final class BookingService {

    private final Clock clock;
    private final Duration holdFor;
    private final Map<String, Show> shows = new HashMap<>();
    private final Map<String, Set<String>> booked = new HashMap<>();
    private final Map<String, Set<String>> held = new HashMap<>();
    private final Map<String, SeatHold> holds = new HashMap<>();

    public BookingService(Clock clock, Duration holdFor) {
        this.clock = clock;
        this.holdFor = holdFor;
    }

    public void addShow(Show show) {
        shows.put(show.id(), show);
        booked.put(show.id(), new HashSet<>());
        held.put(show.id(), new HashSet<>());
    }

    public SeatHold hold(String showId, String userId, Set<String> seats) {
        Show show = show(showId);
        for (String seat : seats) {
            if (!show.seats().contains(seat) || booked.get(showId).contains(seat)
                    || held.get(showId).contains(seat)) {
                throw new SeatsUnavailableException(Set.of(seat));
            }
            held.get(showId).add(seat);
        }
        SeatHold hold = new SeatHold("H-" + UUID.randomUUID(), showId, userId, seats,
                clock.instant().plus(holdFor));
        holds.put(hold.id(), hold);
        return hold;
    }

    public Booking confirm(String holdId) {
        SeatHold hold = holds.remove(holdId);
        if (hold == null) {
            throw new HoldExpiredException(holdId);
        }
        held.get(hold.showId()).removeAll(hold.seats());
        booked.get(hold.showId()).addAll(hold.seats());
        return new Booking("B-" + UUID.randomUUID(), hold.showId(), hold.userId(), hold.seats(), clock.instant());
    }

    public Set<String> available(String showId) {
        Set<String> free = new HashSet<>(show(showId).seats());
        free.removeAll(booked.get(showId));
        free.removeAll(held.get(showId));
        return free;
    }

    private Show show(String showId) {
        Show show = shows.get(showId);
        if (show == null) {
            throw new IllegalArgumentException("no show " + showId);
        }
        return show;
    }
}
