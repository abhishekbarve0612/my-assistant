package dev.citypass.alerts;

@FunctionalInterface
public interface Subscriber {

    void receive(Alert alert);
}
