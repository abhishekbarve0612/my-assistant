package dev.citypass.parking;

/** One parking spot. It knows whether it's free and refuses a second vehicle. */
public final class Spot {

    private final String id;
    private final int level;
    private final int distanceFromGate;
    private final SpotType type;
    private Vehicle parked;

    public Spot(String id, int level, int distanceFromGate, SpotType type) {
        this.id = id;
        this.level = level;
        this.distanceFromGate = distanceFromGate;
        this.type = type;
    }

    public boolean isFree() {
        return parked == null;
    }

    void occupy(Vehicle vehicle) {
        if (!isFree()) {
            throw new IllegalStateException("spot " + id + " is taken");
        }
        parked = vehicle;
    }

    void free() {
        parked = null;
    }

    public String id() {
        return id;
    }

    public int level() {
        return level;
    }

    public int distanceFromGate() {
        return distanceFromGate;
    }

    public SpotType type() {
        return type;
    }
}
