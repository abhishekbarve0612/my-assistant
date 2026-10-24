package dev.citypass.lifts;

import java.util.List;

/** Strategy: which car answers a hall call. */
public interface DispatchStrategy {

    Elevator choose(HallCall call, List<Elevator> cars);
}
