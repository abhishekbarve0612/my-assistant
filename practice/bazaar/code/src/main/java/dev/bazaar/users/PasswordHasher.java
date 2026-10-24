package dev.bazaar.users;

/**
 * Turns a password into something safe to store. The service depends on this interface, not
 * on a hashing library, so the algorithm can change without touching registration.
 */
public interface PasswordHasher {

    String hash(String rawPassword);

    boolean matches(String rawPassword, String storedHash);
}
