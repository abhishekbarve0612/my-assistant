package dev.citypass.rooms;

import java.util.Comparator;
import java.util.List;
import java.util.Optional;

/** Finds a room for a meeting: big enough, free, and the smallest such room. */
public final class RoomScheduler {

    private final List<RoomCalendar> calendars;

    public RoomScheduler(List<RoomCalendar> calendars) {
        this.calendars = List.copyOf(calendars);
    }

    public Optional<RoomCalendar> findRoom(int people, Slot slot) {
        return calendars.stream()
                .filter(c -> c.room().capacity() >= people)
                .filter(c -> c.isFree(slot))
                .min(Comparator.comparingInt(c -> c.room().capacity()));
    }

    public Optional<RoomBooking> bookAny(String organiser, int people, Slot slot) {
        return findRoom(people, slot).map(calendar -> calendar.book(organiser, slot));
    }
}
