package dev.citypass.lifts;

/** Someone on a floor pressed up or down. */
public record HallCall(int floor, Direction wants) {
}
