package dev.citypass.lifts;

import java.util.TreeSet;

/**
 * One car: its floor, the floors it must stop at, and what it's doing. What it does on each
 * tick is one big switch on the mode, with the direction kept in a second field that only
 * means something in some modes.
 */
public final class Elevator {

    private enum Mode { IDLE, MOVING, DOORS_OPEN }

    private final String id;
    private final int lowest;
    private final int highest;
    private int floor;
    private final TreeSet<Integer> stops = new TreeSet<>();
    private Mode mode = Mode.IDLE;
    private Direction direction = Direction.NONE;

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
        switch (mode) {
            case IDLE -> {
                if (stops.contains(floor)) {
                    mode = Mode.DOORS_OPEN;
                    direction = Direction.NONE;
                    return;
                }
                Integer target = nearestStop();
                if (target != null) {
                    mode = Mode.MOVING;
                    direction = target > floor ? Direction.UP : Direction.DOWN;
                }
            }
            case MOVING -> {
                floor += direction == Direction.UP ? 1 : -1;
                floor = Math.max(lowest, Math.min(highest, floor));
                if (stops.contains(floor)) {
                    mode = Mode.DOORS_OPEN;
                }
            }
            case DOORS_OPEN -> {
                stops.remove(floor);
                if (direction != Direction.NONE && hasStopsTowards(direction)) {
                    mode = Mode.MOVING;
                } else {
                    Direction other = direction == Direction.UP ? Direction.DOWN : Direction.UP;
                    if (hasStopsTowards(other)) {
                        mode = Mode.MOVING;
                        direction = other;
                    } else {
                        mode = Mode.IDLE;
                        direction = Direction.NONE;
                    }
                }
            }
        }
    }

    private boolean hasStopsTowards(Direction d) {
        return switch (d) {
            case UP -> stops.higher(floor) != null;
            case DOWN -> stops.lower(floor) != null;
            case NONE -> false;
        };
    }

    private Integer nearestStop() {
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

    public String id() {
        return id;
    }

    public int floor() {
        return floor;
    }

    /** The way it's travelling; NONE unless it's moving. */
    public Direction direction() {
        return mode == Mode.MOVING ? direction : Direction.NONE;
    }

    public boolean isIdle() {
        return mode == Mode.IDLE && stops.isEmpty();
    }

    public String stateName() {
        return switch (mode) {
            case IDLE -> "Idle";
            case MOVING -> "Moving";
            case DOORS_OPEN -> "DoorsOpen";
        };
    }
}
