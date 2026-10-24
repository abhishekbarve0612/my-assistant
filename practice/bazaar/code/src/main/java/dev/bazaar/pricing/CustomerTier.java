package dev.bazaar.pricing;

/** Loyalty tiers and the extra percent off each one earns. */
public enum CustomerTier {
    REGULAR(0),
    SILVER(3),
    GOLD(5);

    private final int loyaltyPercent;

    CustomerTier(int loyaltyPercent) {
        this.loyaltyPercent = loyaltyPercent;
    }

    public int loyaltyPercent() {
        return loyaltyPercent;
    }
}
