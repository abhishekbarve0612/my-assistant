package dev.bazaar.notifications;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/** Logs instead of sending, so the app runs without a mail server. */
@Component
public class EmailSender implements NotificationSender {

    private static final Logger log = LoggerFactory.getLogger(EmailSender.class);

    @Override
    public Channel channel() {
        return Channel.EMAIL;
    }

    @Override
    public void send(Long customerId, String subject, String body) {
        log.info("EMAIL to customer {}: {}\n{}", customerId, subject, body);
    }
}
