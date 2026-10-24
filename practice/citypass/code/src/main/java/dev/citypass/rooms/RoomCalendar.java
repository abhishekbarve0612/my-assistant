package dev.citypass.rooms;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.UUID;

/**
 * One room's bookings, kept sorted by start time in a TreeMap. Because bookings never
 * overlap, a new slot can only clash with its nearest neighbours: the booking starting just
 * before it (floorEntry) and the one starting at or after it (ceilingEntry). That makes the
 * check O(log n) instead of scanning every booking.
 */
public final class RoomCalendar {

    private final MeetingRoom room;
    private final TreeMap<LocalDateTime, RoomBooking> byStart = new TreeMap<>();

    public RoomCalendar(MeetingRoom room) {
        this.room = room;
    }

    public synchronized boolean isFree(Slot slot) {
        Map.Entry<LocalDateTime, RoomBooking> before = byStart.floorEntry(slot.start());
        if (before != null && before.getValue().slot().overlaps(slot)) {
            return false;
        }
        Map.Entry<LocalDateTime, RoomBooking> after = byStart.ceilingEntry(slot.start());
        return after == null || !after.getValue().slot().overlaps(slot);
    }

    public synchronized RoomBooking book(String organiser, Slot slot) {
        if (!isFree(slot)) {
            throw new IllegalStateException(room.name() + " is taken for " + slot);
        }
        RoomBooking booking = new RoomBooking("RB-" + UUID.randomUUID(), room.id(), organiser, slot);
        byStart.put(slot.start(), booking);
        return booking;
    }

    public synchronized boolean cancel(String bookingId) {
        return byStart.values().removeIf(b -> b.id().equals(bookingId));
    }

    public synchronized List<RoomBooking> bookingsOn(LocalDateTime dayStart) {
        return new ArrayList<>(byStart.subMap(dayStart, dayStart.plusDays(1)).values());
    }

    public MeetingRoom room() {
        return room;
    }
}
