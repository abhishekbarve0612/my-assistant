package dev.citypass.lifts;

/**
 * Moving one floor per tick. It keeps going in one direction while there are stops that way
 * (the "elevator algorithm"), stopping at each one on the way.
 */
public final class MovingState implements ElevatorState {

    private final Direction direction;

    public MovingState(Direction direction) {
        this.direction = direction;
    }

    @Override
    public Direction direction() {
        return direction;
    }

    @Override
    public ElevatorState tick(Elevator elevator) {
        elevator.moveOneFloor(direction);
        if (elevator.hasStopAt(elevator.floor())) {
            return new DoorsOpenState(direction);
        }
        return this;
    }
}
