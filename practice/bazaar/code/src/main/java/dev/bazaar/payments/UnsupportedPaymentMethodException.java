package dev.bazaar.payments;

import dev.bazaar.common.RuleViolation;

public class UnsupportedPaymentMethodException extends RuleViolation {

    public UnsupportedPaymentMethodException(PaymentMethod method) {
        super("Payment method " + method + " is not available");
    }
}
