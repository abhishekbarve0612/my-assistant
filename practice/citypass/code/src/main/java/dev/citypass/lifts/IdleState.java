package dev.citypass.lifts;

/** Doors closed, nowhere to go. Starts moving towards the nearest stop when one appears. */
public final class IdleState implements ElevatorState {

    @Override
    public Direction direction() {
        return Direction.NONE;
    }

    @Override
    public ElevatorState tick(Elevator elevator) {
        if (elevator.hasStopAt(elevator.floor())) {
            return new DoorsOpenState(Direction.NONE);
        }
        Integer target = elevator.nearestStop();
        if (target == null) {
            return this;
        }
        return target > elevator.floor() ? new MovingState(Direction.UP) : new MovingState(Direction.DOWN);
    }
}
