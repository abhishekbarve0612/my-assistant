package dev.citypass.rides;

public record Ride(String id, RideRequest request, Driver driver, double pickupKm, long farePaise) {
}
