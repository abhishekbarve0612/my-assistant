package dev.bazaar.inventory;

import java.util.Map;

/** Stock held for one checkout: product id to quantity. Released if payment fails. */
public record Reservation(String id, Map<Long, Integer> quantities) {

    public Reservation {
        quantities = Map.copyOf(quantities);
    }
}
