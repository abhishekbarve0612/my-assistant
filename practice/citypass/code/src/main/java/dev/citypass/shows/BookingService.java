package dev.citypass.shows;

import java.time.Clock;
import java.time.Duration;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.locks.ReentrantLock;

/**
 * Seat booking in two steps, like most ticket sites: hold seats for a few minutes, then
 * confirm. A seat is taken while it is held or booked. Each show has its own lock, so two
 * people grabbing the same seat can't both win, while different shows don't wait on each
 * other.
 */
public final class BookingService {

    private final Clock clock;
    private final Duration holdFor;
    private final Map<String, Show> shows = new ConcurrentHashMap<>();
    private final Map<String, ReentrantLock> locks = new ConcurrentHashMap<>();
    // Concurrent maps because different shows use them at once; one show's entries are
    // only changed while that show's lock is held.
    private final Map<String, Set<String>> booked = new ConcurrentHashMap<>();
    private final Map<String, SeatHold> holds = new ConcurrentHashMap<>();

    public BookingService(Clock clock, Duration holdFor) {
        this.clock = clock;
        this.holdFor = holdFor;
    }

    public void addShow(Show show) {
        shows.put(show.id(), show);
        locks.put(show.id(), new ReentrantLock());
        withLock(show.id(), () -> booked.put(show.id(), new HashSet<>()));
    }

    /** Holds all the seats or none. Throws when any seat is unknown, held or booked. */
    public SeatHold hold(String showId, String userId, Set<String> seats) {
        Show show = show(showId);
        return withLock(showId, () -> {
            releaseExpired(showId);
            Set<String> unavailable = new HashSet<>();
            for (String seat : seats) {
                if (!show.seats().contains(seat) || taken(showId).contains(seat)) {
                    unavailable.add(seat);
                }
            }
            if (!unavailable.isEmpty()) {
                throw new SeatsUnavailableException(unavailable);
            }
            SeatHold hold = new SeatHold("H-" + UUID.randomUUID(), showId, userId, seats,
                    clock.instant().plus(holdFor));
            holds.put(hold.id(), hold);
            return hold;
        });
    }

    /** Turns a live hold into a booking. An expired hold can't be confirmed. */
    public Booking confirm(String holdId) {
        String showId = findShowOfHold(holdId);
        return withLock(showId, () -> {
            SeatHold hold = holds.remove(holdId);
            if (hold == null || hold.isExpired(clock.instant())) {
                throw new HoldExpiredException(holdId);
            }
            booked.get(showId).addAll(hold.seats());
            return new Booking("B-" + UUID.randomUUID(), showId, hold.userId(), hold.seats(), clock.instant());
        });
    }

    public Set<String> available(String showId) {
        Show show = show(showId);
        return withLock(showId, () -> {
            releaseExpired(showId);
            Set<String> free = new HashSet<>(show.seats());
            free.removeAll(taken(showId));
            return free;
        });
    }

    /** Drops holds whose time is up, so their seats are free again. Call with the lock held. */
    private void releaseExpired(String showId) {
        holds.values().removeIf(h -> h.showId().equals(showId) && h.isExpired(clock.instant()));
    }

    private Set<String> taken(String showId) {
        Set<String> taken = new HashSet<>(booked.get(showId));
        holds.values().stream().filter(h -> h.showId().equals(showId)).forEach(h -> taken.addAll(h.seats()));
        return taken;
    }

    private String findShowOfHold(String holdId) {
        SeatHold hold = holds.get(holdId);
        if (hold == null) {
            throw new HoldExpiredException(holdId);
        }
        return hold.showId();
    }

    private Show show(String showId) {
        Show show = shows.get(showId);
        if (show == null) {
            throw new IllegalArgumentException("no show " + showId);
        }
        return show;
    }

    private <T> T withLock(String showId, java.util.function.Supplier<T> work) {
        ReentrantLock lock = locks.get(showId);
        lock.lock();
        try {
            return work.get();
        } finally {
            lock.unlock();
        }
    }
}
