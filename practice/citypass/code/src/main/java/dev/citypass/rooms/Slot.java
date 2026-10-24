package dev.citypass.rooms;

import java.time.LocalDateTime;

/** A half-open interval [start, end): a meeting ending at 10:00 doesn't clash with one at 10:00. */
public record Slot(LocalDateTime start, LocalDateTime end) {

    public Slot {
        if (!end.isAfter(start)) {
            throw new IllegalArgumentException("a slot must end after it starts");
        }
    }

    public boolean overlaps(Slot other) {
        return start.isBefore(other.end) && other.start.isBefore(end);
    }
}
