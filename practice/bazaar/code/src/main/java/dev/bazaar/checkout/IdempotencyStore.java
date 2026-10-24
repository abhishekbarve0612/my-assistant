package dev.bazaar.checkout;

import dev.bazaar.common.RuleViolation;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Supplier;

/**
 * Makes "pay" safe to retry. A client sends the same Idempotency-Key when it retries after a
 * timeout; the second call gets the first call's result instead of charging again. A key
 * reused for a different request is refused.
 */
public class IdempotencyStore {

    private record Entry(String fingerprint, CheckoutResult result) {
    }

    private final Map<String, Entry> entries = new ConcurrentHashMap<>();

    /**
     * Runs work once per key. computeIfAbsent holds the key while work runs, so two
     * simultaneous retries can't both charge.
     */
    public CheckoutResult once(String key, String fingerprint, Supplier<CheckoutResult> work) {
        Entry entry = entries.computeIfAbsent(key, k -> new Entry(fingerprint, work.get()));
        if (!entry.fingerprint().equals(fingerprint)) {
            throw new RuleViolation("This Idempotency-Key was already used for a different checkout");
        }
        return entry.result();
    }
}
