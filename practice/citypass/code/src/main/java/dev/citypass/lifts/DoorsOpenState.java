package dev.citypass.lifts;

/** Doors open for one tick. Then carry on the same way if there are stops that way, else turn or idle. */
public final class DoorsOpenState implements ElevatorState {

    private final Direction wasGoing;

    public DoorsOpenState(Direction wasGoing) {
        this.wasGoing = wasGoing;
    }

    @Override
    public Direction direction() {
        return Direction.NONE;
    }

    @Override
    public ElevatorState tick(Elevator elevator) {
        elevator.clearStop(elevator.floor());
        if (wasGoing != Direction.NONE && elevator.hasStopsTowards(wasGoing)) {
            return new MovingState(wasGoing);
        }
        Direction other = wasGoing == Direction.UP ? Direction.DOWN : Direction.UP;
        if (elevator.hasStopsTowards(other)) {
            return new MovingState(other);
        }
        return new IdleState();
    }
}
