package dev.citypass.alerts;

public class SendFailed extends Exception {

    private final boolean retryable;

    public SendFailed(String message, boolean retryable) {
        super(message);
        this.retryable = retryable;
    }

    public boolean isRetryable() {
        return retryable;
    }
}
