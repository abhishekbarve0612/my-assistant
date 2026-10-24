package dev.bazaar.orders;

import java.math.BigDecimal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/orders")
public class OrderController {

    public record OrderView(String id, Long customerId, OrderStatus status, BigDecimal total) {

        static OrderView of(Order order) {
            return new OrderView(order.id(), order.customerId(), order.status(), order.total().amount());
        }
    }

    private final OrderService orders;

    public OrderController(OrderService orders) {
        this.orders = orders;
    }

    @GetMapping("/{id}")
    public OrderView get(@PathVariable String id) {
        return OrderView.of(orders.get(id));
    }

    @PostMapping("/{id}/ship")
    public OrderView ship(@PathVariable String id) {
        return OrderView.of(orders.ship(id));
    }

    @PostMapping("/{id}/cancel")
    public OrderView cancel(@PathVariable String id) {
        return OrderView.of(orders.cancel(id));
    }
}
