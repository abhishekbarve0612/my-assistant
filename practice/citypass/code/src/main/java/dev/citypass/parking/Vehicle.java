package dev.citypass.parking;

/** A vehicle at the gate. The plate is stored upper-case with no spaces. */
public record Vehicle(String plate, VehicleType type) {

    public Vehicle {
        if (plate == null || plate.isBlank()) {
            throw new IllegalArgumentException("a plate is required");
        }
        plate = plate.replace(" ", "").toUpperCase();
    }
}
