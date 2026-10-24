package dev.citypass.shows;

import java.time.Instant;
import java.util.LinkedHashSet;
import java.util.Set;

/** A screening or event with a fixed seat map, e.g. A1..A10, B1..B10. */
public record Show(String id, String title, Instant startsAt, Set<String> seats) {

    public Show {
        seats = Set.copyOf(seats);
    }

    /** Rows A, B, ... each with seatsPerRow seats. */
    public static Show withGrid(String id, String title, Instant startsAt, int rows, int seatsPerRow) {
        Set<String> seats = new LinkedHashSet<>();
        for (int r = 0; r < rows; r++) {
            for (int s = 1; s <= seatsPerRow; s++) {
                seats.add((char) ('A' + r) + String.valueOf(s));
            }
        }
        return new Show(id, title, startsAt, seats);
    }
}
