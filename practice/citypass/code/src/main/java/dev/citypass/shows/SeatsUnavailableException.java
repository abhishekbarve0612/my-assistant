package dev.citypass.shows;

import java.util.Set;

public class SeatsUnavailableException extends RuntimeException {

    public SeatsUnavailableException(Set<String> seats) {
        super("Seats not available: " + seats);
    }
}
