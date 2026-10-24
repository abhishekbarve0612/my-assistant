package dev.citypass.lifts;

import java.util.Comparator;
import java.util.List;

/**
 * The car that will reach the floor soonest, roughly: an idle car or one already heading
 * towards the caller in the direction they want costs its distance; any other car costs its
 * distance plus a penalty for having to turn round.
 */
public final class NearestCarStrategy implements DispatchStrategy {

    private static final int TURN_PENALTY = 10;

    @Override
    public Elevator choose(HallCall call, List<Elevator> cars) {
        return cars.stream().min(Comparator.comparingInt(car -> cost(car, call))).orElseThrow();
    }

    private int cost(Elevator car, HallCall call) {
        int distance = Math.abs(car.floor() - call.floor());
        if (car.isIdle()) {
            return distance;
        }
        boolean headingTowards = (car.direction() == Direction.UP && call.floor() >= car.floor())
                || (car.direction() == Direction.DOWN && call.floor() <= car.floor());
        if (headingTowards && car.direction() == call.wants()) {
            return distance;
        }
        return distance + TURN_PENALTY;
    }
}
