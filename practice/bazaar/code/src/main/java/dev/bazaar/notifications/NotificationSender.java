package dev.bazaar.notifications;

/** Sends a finished message on one channel. */
public interface NotificationSender {

    Channel channel();

    void send(Long customerId, String subject, String body);
}
