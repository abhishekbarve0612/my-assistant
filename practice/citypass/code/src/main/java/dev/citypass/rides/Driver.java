package dev.citypass.rides;

/** A driver's position and whether they can take a ride. */
public final class Driver {

    private final String id;
    private final String name;
    private Location location;
    private boolean available = true;

    public Driver(String id, String name, Location location) {
        this.id = id;
        this.name = name;
        this.location = location;
    }

    public void moveTo(Location location) {
        this.location = location;
    }

    void assign() {
        if (!available) {
            throw new IllegalStateException(id + " is already on a ride");
        }
        available = false;
    }

    void release() {
        available = true;
    }

    public String id() {
        return id;
    }

    public String name() {
        return name;
    }

    public Location location() {
        return location;
    }

    public boolean isAvailable() {
        return available;
    }
}
