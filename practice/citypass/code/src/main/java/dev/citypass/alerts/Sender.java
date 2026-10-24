package dev.citypass.alerts;

/** Sends one alert somewhere outside (SMS, push). May fail with SendFailed. */
public interface Sender {

    void send(Alert alert) throws SendFailed;
}
