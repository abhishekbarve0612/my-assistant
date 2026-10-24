package dev.citypass.parking;

/** What kind of vehicle, and which spot types it may use, best fit first. */
public enum VehicleType {
    BIKE(SpotType.BIKE, SpotType.COMPACT),
    CAR(SpotType.COMPACT, SpotType.LARGE),
    VAN(SpotType.LARGE);
    // TODO(step 1): an electric car prefers an EV spot, but can use a compact or large one.

    private final SpotType[] fits;

    VehicleType(SpotType... fits) {
        this.fits = fits;
    }

    public SpotType[] fits() {
        return fits.clone();
    }
}
