package dev.citypass.shows;

import java.time.Instant;
import java.util.Set;

public record Booking(String id, String showId, String userId, Set<String> seats, Instant bookedAt) {
}
