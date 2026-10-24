package dev.bazaar.payments;

/** What came back. A declined payment is a normal result, not an exception. */
public record PaymentResult(boolean approved, String reference, String message) {

    public static PaymentResult approved(String reference) {
        return new PaymentResult(true, reference, "approved");
    }

    public static PaymentResult declined(String message) {
        return new PaymentResult(false, null, message);
    }
}
