package dev.citypass.rooms;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.UUID;

/**
 * One room's bookings, in a list. Every check scans all of them, and bookingsOn sorts every
 * time it's asked. Fine for ten bookings; slow for a year of them.
 */
public final class RoomCalendar {

    private final MeetingRoom room;
    private final List<RoomBooking> bookings = new ArrayList<>();

    public RoomCalendar(MeetingRoom room) {
        this.room = room;
    }

    public synchronized boolean isFree(Slot slot) {
        for (RoomBooking booking : bookings) {
            if (booking.slot().overlaps(slot)) {
                return false;
            }
        }
        return true;
    }

    public synchronized RoomBooking book(String organiser, Slot slot) {
        if (!isFree(slot)) {
            throw new IllegalStateException(room.name() + " is taken for " + slot);
        }
        RoomBooking booking = new RoomBooking("RB-" + UUID.randomUUID(), room.id(), organiser, slot);
        bookings.add(booking);
        return booking;
    }

    public synchronized boolean cancel(String bookingId) {
        return bookings.removeIf(b -> b.id().equals(bookingId));
    }

    public synchronized List<RoomBooking> bookingsOn(LocalDateTime dayStart) {
        List<RoomBooking> day = new ArrayList<>();
        for (RoomBooking booking : bookings) {
            LocalDateTime start = booking.slot().start();
            if (!start.isBefore(dayStart) && start.isBefore(dayStart.plusDays(1))) {
                day.add(booking);
            }
        }
        day.sort(Comparator.comparing(b -> b.slot().start()));
        return day;
    }

    public MeetingRoom room() {
        return room;
    }
}
