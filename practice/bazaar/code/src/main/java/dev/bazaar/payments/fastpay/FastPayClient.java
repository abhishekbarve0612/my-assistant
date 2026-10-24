package dev.bazaar.payments.fastpay;

import java.util.concurrent.atomic.AtomicLong;

/**
 * Stands in for a third-party UPI SDK we can't change. Its names and types don't match ours:
 * amounts in paise, a status code instead of a boolean, and its own response class.
 */
public class FastPayClient {

    private final AtomicLong sequence = new AtomicLong(1000);

    public FastPayResponse collect(String vpa, long amountPaise, String merchantRef) {
        if (!vpa.contains("@")) {
            return new FastPayResponse("E101", null, "invalid VPA");
        }
        if (amountPaise > 10_000_000) {
            return new FastPayResponse("E205", null, "amount over UPI limit");
        }
        return new FastPayResponse("S000", "FP" + sequence.incrementAndGet(), "collected for " + merchantRef);
    }
}
