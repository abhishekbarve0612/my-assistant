package dev.citypass.shows;

public class HoldExpiredException extends RuntimeException {

    public HoldExpiredException(String holdId) {
        super("Hold " + holdId + " has expired or doesn't exist");
    }
}
