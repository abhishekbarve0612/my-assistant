package dev.bazaar.notifications;

import dev.bazaar.orders.events.OrderPlaced;
import org.springframework.stereotype.Component;

@Component
public class OrderPlacedMessage extends MessageTemplate<OrderPlaced> {

    @Override
    public String subject(OrderPlaced event) {
        return "We've got your order " + event.orderId();
    }

    @Override
    protected String details(OrderPlaced event) {
        return "Your order " + event.orderId() + " for ₹" + event.total().toPlainString()
                + " is placed. We'll tell you when it ships.";
    }
}
