package dev.citypass.lifts;

import java.util.List;

/** The first idle car, or car 1 if none is idle. Simple and often slow. */
public final class FirstComeStrategy implements DispatchStrategy {

    @Override
    public Elevator choose(HallCall call, List<Elevator> cars) {
        return cars.stream().filter(Elevator::isIdle).findFirst().orElse(cars.get(0));
    }
}
