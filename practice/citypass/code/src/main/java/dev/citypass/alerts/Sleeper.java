package dev.citypass.alerts;

/** Waits. Passed in so a demo or a test can skip the real waiting. */
@FunctionalInterface
public interface Sleeper {

    void sleep(long millis) throws InterruptedException;
}
