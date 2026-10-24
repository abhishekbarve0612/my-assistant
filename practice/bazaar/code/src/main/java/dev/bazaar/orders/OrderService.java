package dev.bazaar.orders;

import dev.bazaar.common.Money;
import dev.bazaar.common.NotFoundException;
import dev.bazaar.orders.events.OrderCancelled;
import dev.bazaar.orders.events.OrderPlaced;
import dev.bazaar.orders.events.OrderShipped;
import java.time.Clock;
import java.util.List;
import java.util.UUID;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;

/**
 * Places orders and moves them along. After each move it publishes an event; it doesn't know
 * who listens (notifications does, today).
 */
@Service
public class OrderService {

    /** A line of a new order, as checkout hands it over. */
    public record NewLine(Long productId, String name, Money unitPrice, int quantity) {
    }

    private final OrderRepository orders;
    private final ApplicationEventPublisher events;
    private final Clock clock;

    public OrderService(OrderRepository orders, ApplicationEventPublisher events, Clock clock) {
        this.orders = orders;
        this.events = events;
        this.clock = clock;
    }

    public Order place(Long customerId, List<NewLine> lines, Money discount, String address) {
        Order.Builder builder = Order.builder()
                .id("ord-" + UUID.randomUUID().toString().substring(0, 8))
                .customer(customerId)
                .discount(discount)
                .shipTo(address)
                .placedAt(clock.instant());
        lines.forEach(l -> builder.line(l.productId(), l.name(), l.unitPrice(), l.quantity()));
        Order order = orders.save(builder.build());
        events.publishEvent(new OrderPlaced(order.id(), customerId, order.total().amount()));
        return order;
    }

    public Order markPaid(String orderId) {
        Order order = get(orderId);
        order.pay();
        return order;
    }

    public Order ship(String orderId) {
        Order order = get(orderId);
        order.ship();
        events.publishEvent(new OrderShipped(order.id(), order.customerId(), order.shippingAddress()));
        return order;
    }

    public Order cancel(String orderId) {
        Order order = get(orderId);
        boolean wasPaid = order.status() == OrderStatus.PAID;
        order.cancel();
        events.publishEvent(new OrderCancelled(order.id(), order.customerId(), wasPaid));
        return order;
    }

    public Order get(String orderId) {
        return orders.find(orderId).orElseThrow(() -> new NotFoundException("Order", orderId));
    }
}
