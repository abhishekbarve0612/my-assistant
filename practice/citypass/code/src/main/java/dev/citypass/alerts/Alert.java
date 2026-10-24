package dev.citypass.alerts;

import java.time.Instant;

/** Something to tell people about, on a topic like "shows.cancelled" or "rides.surge". */
public record Alert(String topic, String message, Instant at) {
}
