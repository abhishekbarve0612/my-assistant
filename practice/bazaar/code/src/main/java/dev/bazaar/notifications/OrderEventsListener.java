package dev.bazaar.notifications;

import dev.bazaar.orders.events.OrderPlaced;
import dev.bazaar.orders.events.OrderShipped;
import java.util.List;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

/**
 * Observer: listens for order events and tells the customer on every channel. The orders
 * module publishes events and never calls this class, so adding a channel or a new kind of
 * message doesn't touch orders or checkout.
 */
@Component
public class OrderEventsListener {

    private final List<NotificationSender> senders;
    private final OrderPlacedMessage placed;
    private final OrderShippedMessage shipped;

    public OrderEventsListener(List<NotificationSender> senders, OrderPlacedMessage placed,
            OrderShippedMessage shipped) {
        this.senders = senders;
        this.placed = placed;
        this.shipped = shipped;
    }

    @EventListener
    public void on(OrderPlaced event) {
        broadcast(event.customerId(), placed.subject(event), placed.render(event));
    }

    @EventListener
    public void on(OrderShipped event) {
        broadcast(event.customerId(), shipped.subject(event), shipped.render(event));
    }

    private void broadcast(Long customerId, String subject, String body) {
        for (NotificationSender sender : senders) {
            sender.send(customerId, subject, body);
        }
    }
}
