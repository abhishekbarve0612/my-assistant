package dev.bazaar.pricing;

import dev.bazaar.common.Money;

/** One line on the receipt: "SAVE10: -₹120.00". */
public record AppliedDiscount(String label, Money amount) {
}
