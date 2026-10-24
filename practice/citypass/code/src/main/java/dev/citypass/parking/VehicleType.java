package dev.citypass.parking;

/** What kind of vehicle, and which spot types it may use, best fit first. */
public enum VehicleType {
    BIKE(SpotType.BIKE, SpotType.COMPACT),
    CAR(SpotType.COMPACT, SpotType.LARGE),
    VAN(SpotType.LARGE),
    ELECTRIC_CAR(SpotType.EV, SpotType.COMPACT, SpotType.LARGE);

    private final SpotType[] fits;

    VehicleType(SpotType... fits) {
        this.fits = fits;
    }

    public SpotType[] fits() {
        return fits.clone();
    }
}
