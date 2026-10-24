package dev.citypass.rides;

public record RideRequest(String riderId, Location pickup, Location dropoff) {
}
