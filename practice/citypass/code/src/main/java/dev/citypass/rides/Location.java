package dev.citypass.rides;

/** A point on a simple city grid, in kilometres. */
public record Location(double x, double y) {

    public double distanceTo(Location other) {
        return Math.hypot(x - other.x, y - other.y);
    }
}
