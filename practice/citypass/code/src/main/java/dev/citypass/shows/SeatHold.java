package dev.citypass.shows;

import java.time.Instant;
import java.util.Set;

/** Seats kept for one user for a few minutes while they pay. */
public record SeatHold(String id, String showId, String userId, Set<String> seats, Instant expiresAt) {

    public SeatHold {
        seats = Set.copyOf(seats);
    }

    public boolean isExpired(Instant now) {
        return !now.isBefore(expiresAt);
    }
}
