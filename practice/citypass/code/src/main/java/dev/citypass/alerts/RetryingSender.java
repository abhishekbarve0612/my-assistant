package dev.citypass.alerts;

import java.util.Random;

/**
 * Decorator over a Sender that retries failures that are worth retrying, waiting longer each
 * time: base, 2 x base, 4 x base... plus up to 50% random jitter so many clients don't retry
 * in step. A failure that isn't retryable (a bad phone number) is passed on at once.
 */
public final class RetryingSender implements Sender {

    private final Sender inner;
    private final int maxAttempts;
    private final long baseDelayMillis;
    private final Sleeper sleeper;
    private final Random random;

    public RetryingSender(Sender inner, int maxAttempts, long baseDelayMillis, Sleeper sleeper, Random random) {
        this.inner = inner;
        this.maxAttempts = maxAttempts;
        this.baseDelayMillis = baseDelayMillis;
        this.sleeper = sleeper;
        this.random = random;
    }

    @Override
    public void send(Alert alert) throws SendFailed {
        for (int attempt = 1; ; attempt++) {
            try {
                inner.send(alert);
                return;
            } catch (SendFailed e) {
                if (!e.isRetryable() || attempt >= maxAttempts) {
                    throw e;
                }
                long delay = baseDelayMillis << (attempt - 1);
                long jitter = (long) (delay * 0.5 * random.nextDouble());
                try {
                    sleeper.sleep(delay + jitter);
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    throw new SendFailed("interrupted while waiting to retry", false);
                }
            }
        }
    }
}
