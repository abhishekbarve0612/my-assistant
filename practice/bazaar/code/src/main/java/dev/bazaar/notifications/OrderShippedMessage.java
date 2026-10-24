package dev.bazaar.notifications;

import dev.bazaar.orders.events.OrderShipped;
import org.springframework.stereotype.Component;

@Component
public class OrderShippedMessage extends MessageTemplate<OrderShipped> {

    @Override
    public String subject(OrderShipped event) {
        return "Order " + event.orderId() + " is on its way";
    }

    @Override
    protected String details(OrderShipped event) {
        return "Your order " + event.orderId() + " has shipped to " + event.shippingAddress() + ".";
    }
}
