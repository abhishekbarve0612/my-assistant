package dev.citypass.rooms;

public record RoomBooking(String id, String roomId, String organiser, Slot slot) {
}
