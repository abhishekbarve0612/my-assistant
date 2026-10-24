package dev.bazaar.notifications;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/** Logs instead of sending. SMS has no subject, and long bodies are cut to 160 characters. */
@Component
public class SmsSender implements NotificationSender {

    private static final Logger log = LoggerFactory.getLogger(SmsSender.class);

    @Override
    public Channel channel() {
        return Channel.SMS;
    }

    @Override
    public void send(Long customerId, String subject, String body) {
        String text = body.length() > 160 ? body.substring(0, 157) + "..." : body;
        log.info("SMS to customer {}: {}", customerId, text);
    }
}
