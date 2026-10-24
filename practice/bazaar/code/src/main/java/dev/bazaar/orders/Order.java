package dev.bazaar.orders;

import dev.bazaar.common.Money;
import dev.bazaar.orders.state.OrderState;
import dev.bazaar.orders.state.PlacedState;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;

/**
 * An order. Built only through {@link Builder}, which checks it's complete before it exists.
 * Its lines and money never change after that; only its state moves, and the state decides
 * which moves are allowed.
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
    private OrderState state;

    private Order(Builder b) {
        this.id = b.id;
        this.customerId = b.customerId;
        this.lines = List.copyOf(b.lines);
        this.subtotal = lines.stream().map(OrderLine::lineTotal).reduce(Money.ZERO, Money::plus);
        this.discount = b.discount;
        this.total = subtotal.minus(discount);
        this.shippingAddress = b.shippingAddress;
        this.placedAt = b.placedAt;
        this.state = new PlacedState();
    }

    public static Builder builder() {
        return new Builder();
    }

    public void pay() {
        state = state.pay();
    }

    public void ship() {
        state = state.ship();
    }

    public void deliver() {
        state = state.deliver();
    }

    public void cancel() {
        state = state.cancel();
    }

    public OrderStatus status() {
        return state.status();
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

    /**
     * Builder: an order has several required parts and a few optional ones. Each call names
     * what it sets, and build() refuses an incomplete order instead of creating a broken one.
     */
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
            Money subtotal = lines.stream().map(OrderLine::lineTotal).reduce(Money.ZERO, Money::plus);
            if (discount.isNegative() || discount.compareTo(subtotal) > 0) {
                throw new IllegalStateException("the discount must be between zero and the subtotal");
            }
            return new Order(this);
        }
    }
}
