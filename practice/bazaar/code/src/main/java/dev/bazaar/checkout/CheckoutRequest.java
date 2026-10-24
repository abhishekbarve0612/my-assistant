package dev.bazaar.checkout;

import dev.bazaar.payments.PaymentMethod;
import dev.bazaar.pricing.CustomerTier;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

public record CheckoutRequest(
        String couponCode,
        @NotNull PaymentMethod method,
        @NotBlank String payer,
        @NotBlank String shippingAddress,
        CustomerTier tier) {

    public CustomerTier tierOrRegular() {
        return tier == null ? CustomerTier.REGULAR : tier;
    }
}
