package dev.bazaar.common;

/** Something the caller asked for by id doesn't exist. Mapped to 404 by ApiErrors. */
public class NotFoundException extends RuntimeException {

    public NotFoundException(String what, Object id) {
        super(what + " " + id + " was not found");
    }
}
