package dev.citypass.parking;

import java.time.Duration;

public record Receipt(Ticket ticket, Duration stayed, long amountPaise) {
}
