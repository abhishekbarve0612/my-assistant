package dev.citypass.lifts;

import java.util.TreeSet;

/** One car: its floor, the floors it must stop at, and its current state. */
public final class Elevator {

    private final String id;
    private final int lowest;
    private final int highest;
    private int floor;
    private final TreeSet<Integer> stops = new TreeSet<>();
    private ElevatorState state = new IdleState();

    public Elevator(String id, int lowest, int highest, int startFloor) {
        this.id = id;
        this.lowest = lowest;
        this.highest = highest;
        this.floor = startFloor;
    }

    public void addStop(int target) {
        if (target < lowest || target > highest) {
            throw new IllegalArgumentException("no floor " + target);
        }
        stops.add(target);
    }

    public void tick() {
        state = state.tick(this);
    }

    boolean hasStopAt(int f) {
        return stops.contains(f);
    }

    void clearStop(int f) {
        stops.remove(f);
    }

    boolean hasStopsTowards(Direction direction) {
        return switch (direction) {
            case UP -> stops.higher(floor) != null;
            case DOWN -> stops.lower(floor) != null;
            case NONE -> false;
        };
    }

    Integer nearestStop() {
        Integer up = stops.ceiling(floor);
        Integer down = stops.floor(floor);
        if (up == null) {
            return down;
        }
        if (down == null) {
            return up;
        }
        return up - floor <= floor - down ? up : down;
    }

    void moveOneFloor(Direction direction) {
        floor += direction == Direction.UP ? 1 : -1;
        floor = Math.max(lowest, Math.min(highest, floor));
    }

    public String id() {
        return id;
    }

    public int floor() {
        return floor;
    }

    public Direction direction() {
        return state.direction();
    }

    public boolean isIdle() {
        return state instanceof IdleState && stops.isEmpty();
    }

    public String stateName() {
        return state.getClass().getSimpleName().replace("State", "");
    }
}
