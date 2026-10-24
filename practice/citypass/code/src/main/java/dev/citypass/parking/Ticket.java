package dev.citypass.parking;

import java.time.Instant;

public record Ticket(String id, Vehicle vehicle, String spotId, SpotType spotType, Instant entry) {
}
