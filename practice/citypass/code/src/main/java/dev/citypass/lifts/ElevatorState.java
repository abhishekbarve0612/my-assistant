package dev.citypass.lifts;

/**
 * State pattern: what an elevator does on each tick depends on its state, and each state
 * decides the next one. Elevator itself has no switch.
 */
public interface ElevatorState {

    Direction direction();

    /** One tick of time: move a floor, open or close doors, or wait. Returns the next state. */
    ElevatorState tick(Elevator elevator);
}
