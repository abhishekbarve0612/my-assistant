package dev.citypass.lifts;

import java.util.List;

/** The cars and the dispatcher. tick() moves time on for every car. */
public final class Building {

    private final List<Elevator> cars;
    private final DispatchStrategy dispatch;

    public Building(List<Elevator> cars, DispatchStrategy dispatch) {
        this.cars = List.copyOf(cars);
        this.dispatch = dispatch;
    }

    public Elevator call(HallCall call) {
        Elevator car = dispatch.choose(call, cars);
        car.addStop(call.floor());
        return car;
    }

    public void tick() {
        cars.forEach(Elevator::tick);
    }

    public List<Elevator> cars() {
        return cars;
    }
}
