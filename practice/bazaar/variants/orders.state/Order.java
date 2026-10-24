package dev.bazaar.orders;

import dev.bazaar.common.Money;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;

/**
 * An order. Built only through {@link Builder}. Its status is an enum, and every move
 * switches on it: the rules for "what can happen next" are spread over four methods.
 */
public final class Order {

    private final String id;
    private final Long customerId;
    private final List<OrderLine> lines;
    private final Money subtotal;
    private final Money discount;
    private final Money total;
    private final String shippingAddress;
    private final Instant placedAt;
    private OrderStatus status;

    private Order(Builder b) {
        this.id = b.id;
        this.customerId = b.customerId;
        this.lines = List.copyOf(b.lines);
        this.subtotal = lines.stream().map(OrderLine::lineTotal).reduce(Money.ZERO, Money::plus);
        this.discount = b.discount;
        this.total = subtotal.minus(discount);
        this.shippingAddress = b.shippingAddress;
        this.placedAt = b.placedAt;
        this.status = OrderStatus.PLACED;
    }

    public static Builder builder() {
        return new Builder();
    }

    public void pay() {
        switch (status) {
            case PLACED -> status = OrderStatus.PAID;
            default -> throw new IllegalOrderMove(status, "paid");
        }
    }

    public void ship() {
        switch (status) {
            case PAID -> status = OrderStatus.SHIPPED;
            default -> throw new IllegalOrderMove(status, "shipped");
        }
    }

    public void deliver() {
        switch (status) {
            case SHIPPED -> status = OrderStatus.DELIVERED;
            default -> throw new IllegalOrderMove(status, "delivered");
        }
    }

    public void cancel() {
        switch (status) {
            case PLACED, PAID -> status = OrderStatus.CANCELLED;
            default -> throw new IllegalOrderMove(status, "cancelled");
        }
    }

    public OrderStatus status() {
        return status;
    }

    public String id() {
        return id;
    }

    public Long customerId() {
        return customerId;
    }

    public List<OrderLine> lines() {
        return lines;
    }

    public Money subtotal() {
        return subtotal;
    }

    public Money discount() {
        return discount;
    }

    public Money total() {
        return total;
    }

    public String shippingAddress() {
        return shippingAddress;
    }

    public Instant placedAt() {
        return placedAt;
    }

    /** Builder: names each part and refuses an incomplete order. */
    public static final class Builder {

        private String id;
        private Long customerId;
        private final List<OrderLine> lines = new ArrayList<>();
        private Money discount = Money.ZERO;
        private String shippingAddress;
        private Instant placedAt;

        private Builder() {
        }

        public Builder id(String id) {
            this.id = id;
            return this;
        }

        public Builder customer(Long customerId) {
            this.customerId = customerId;
            return this;
        }

        public Builder line(Long productId, String name, Money unitPrice, int quantity) {
            this.lines.add(new OrderLine(productId, name, unitPrice, quantity));
            return this;
        }

        public Builder discount(Money discount) {
            this.discount = discount;
            return this;
        }

        public Builder shipTo(String address) {
            this.shippingAddress = address;
            return this;
        }

        public Builder placedAt(Instant placedAt) {
            this.placedAt = placedAt;
            return this;
        }

        public Order build() {
            Objects.requireNonNull(id, "id is required");
            Objects.requireNonNull(customerId, "customer is required");
            Objects.requireNonNull(placedAt, "placedAt is required");
            if (shippingAddress == null || shippingAddress.isBlank()) {
                throw new IllegalStateException("a shipping address is required");
            }
            if (lines.isEmpty()) {
                throw new IllegalStateException("an order needs at least one line");
            }
            return new Order(this);
        }
    }
}
