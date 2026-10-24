package dev.bazaar.gateway;

/** Says whether one more request from `key` (a user, an IP) may go through right now. */
public interface RateLimiter {

    boolean tryAcquire(String key);
}
