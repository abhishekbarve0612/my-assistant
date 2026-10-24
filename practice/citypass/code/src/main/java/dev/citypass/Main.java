package dev.citypass;

import dev.citypass.alerts.Alert;
import dev.citypass.alerts.CommandHistory;
import dev.citypass.alerts.EventBus;
import dev.citypass.alerts.MuteTopicCommand;
import dev.citypass.common.ManualClock;
import dev.citypass.lifts.Building;
import dev.citypass.lifts.Direction;
import dev.citypass.lifts.Elevator;
import dev.citypass.lifts.HallCall;
import dev.citypass.lifts.NearestCarStrategy;
import dev.citypass.parking.HourlyPricing;
import dev.citypass.parking.NearestSpotSelector;
import dev.citypass.parking.ParkingLot;
import dev.citypass.parking.Spot;
import dev.citypass.parking.SpotType;
import dev.citypass.parking.Ticket;
import dev.citypass.parking.Vehicle;
import dev.citypass.parking.VehicleType;
import dev.citypass.rides.DemandSurge;
import dev.citypass.rides.Driver;
import dev.citypass.rides.FareCalculator;
import dev.citypass.rides.Location;
import dev.citypass.rides.NearestDriverMatcher;
import dev.citypass.rides.RideRequest;
import dev.citypass.rides.RideService;
import dev.citypass.rooms.MeetingRoom;
import dev.citypass.rooms.RoomCalendar;
import dev.citypass.rooms.RoomScheduler;
import dev.citypass.rooms.Slot;
import dev.citypass.shows.BookingService;
import dev.citypass.shows.SeatHold;
import dev.citypass.shows.Show;
import dev.citypass.split.EqualSplit;
import dev.citypass.split.ExactSplit;
import dev.citypass.split.Expense;
import dev.citypass.split.Ledger;
import dev.citypass.split.PercentSplit;
import dev.citypass.split.SettleUp;
import dev.citypass.split.SplitKind;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * CityPass: one city app, many small modules. Each package is a classic design problem you
 * can read on its own. This demo runs each one once so you can see it work.
 */
public final class Main {

    public static void main(String[] args) {
        ManualClock clock = new ManualClock(Instant.parse("2026-10-24T09:00:00Z"));

        // parking: a small lot, hourly pricing
        ParkingLot lot = new ParkingLot(
                List.of(new Spot("G-1", 0, 5, SpotType.COMPACT), new Spot("G-2", 0, 10, SpotType.LARGE),
                        new Spot("G-3", 0, 2, SpotType.EV), new Spot("1-1", 1, 3, SpotType.BIKE)),
                new NearestSpotSelector(),
                new HourlyPricing(Map.of(SpotType.BIKE, 1000L, SpotType.COMPACT, 4000L,
                        SpotType.LARGE, 6000L, SpotType.EV, 5000L)),
                clock);
        Ticket ticket = lot.park(new Vehicle("MH 12 AB 1234", VehicleType.CAR)).orElseThrow();
        clock.advance(Duration.ofMinutes(75));
        System.out.println("parking: " + ticket.spotId() + ", paid ₹" + lot.leave(ticket.id()).amountPaise() / 100);

        // shows: hold two seats, confirm
        BookingService bookings = new BookingService(clock, Duration.ofMinutes(5));
        bookings.addShow(Show.withGrid("S1", "Interstellar", clock.instant().plus(Duration.ofHours(3)), 3, 8));
        SeatHold hold = bookings.hold("S1", "abhi", Set.of("A1", "A2"));
        System.out.println("shows: booked " + bookings.confirm(hold.id()).seats() + ", "
                + bookings.available("S1").size() + " seats left");

        // rides: nearest driver, surge pricing
        RideService rides = new RideService(new NearestDriverMatcher(5.0), new FareCalculator(5000, 1500, new DemandSurge()));
        rides.addDriver(new Driver("D1", "Ravi", new Location(0, 0)));
        rides.addDriver(new Driver("D2", "Meera", new Location(2, 1)));
        rides.request(new RideRequest("abhi", new Location(2, 2), new Location(8, 6)))
                .ifPresent(r -> System.out.println("rides: " + r.driver().name() + ", fare ₹" + r.farePaise() / 100));

        // rooms: smallest free room that fits
        RoomCalendar small = new RoomCalendar(new MeetingRoom("R1", "Huddle", 4));
        RoomCalendar big = new RoomCalendar(new MeetingRoom("R2", "Board", 12));
        RoomScheduler rooms = new RoomScheduler(List.of(small, big));
        LocalDateTime ten = LocalDateTime.of(2026, 10, 24, 10, 0);
        rooms.bookAny("abhi", 3, new Slot(ten, ten.plusHours(1)));
        System.out.println("rooms: next 3-person 10:30 meeting goes to "
                + rooms.findRoom(3, new Slot(ten.plusMinutes(30), ten.plusHours(2))).map(c -> c.room().name()).orElse("none"));

        // split: three friends, settle up
        Ledger ledger = new Ledger(List.of(new EqualSplit(), new ExactSplit(), new PercentSplit()));
        ledger.add(new Expense("dinner", "abhi", 300000, List.of("abhi", "sam", "jo"), SplitKind.EQUAL, null));
        ledger.add(new Expense("cab", "sam", 60000, List.of("sam", "jo"), SplitKind.PERCENT, List.of(50L, 50L)));
        System.out.println("split: " + new SettleUp().simplify(ledger.balances()));

        // lifts: two cars, nearest-car dispatch
        Building building = new Building(
                List.of(new Elevator("L1", 0, 10, 0), new Elevator("L2", 0, 10, 8)), new NearestCarStrategy());
        Elevator sent = building.call(new HallCall(7, Direction.DOWN));
        for (int i = 0; i < 3; i++) {
            building.tick();
        }
        System.out.println("lifts: " + sent.id() + " answered floor 7, now at " + sent.floor() + " (" + sent.stateName() + ")");

        // alerts: publish, mute, undo
        EventBus bus = new EventBus();
        bus.subscribe("shows.cancelled", a -> System.out.println("alerts: got '" + a.message() + "'"));
        CommandHistory history = new CommandHistory();
        history.run(new MuteTopicCommand(bus, "shows.cancelled"));
        int whileMuted = bus.publish(new Alert("shows.cancelled", "S1 is cancelled", clock.instant()));
        history.undo();
        bus.publish(new Alert("shows.cancelled", "S2 is cancelled", clock.instant()));
        System.out.println("alerts: delivered while muted: " + whileMuted);
    }
}
