package dev.bazaar.common;

/** A business rule said no (a cart limit, an illegal order move). Mapped to 409. */
public class RuleViolation extends RuntimeException {

    public RuleViolation(String message) {
        super(message);
    }
}
