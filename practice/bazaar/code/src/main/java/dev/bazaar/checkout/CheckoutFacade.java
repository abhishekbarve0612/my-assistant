package dev.bazaar.checkout;

import dev.bazaar.cart.Cart;
import dev.bazaar.cart.CartLine;
import dev.bazaar.cart.CartService;
import dev.bazaar.common.RuleViolation;
import dev.bazaar.inventory.InventoryService;
import dev.bazaar.inventory.Reservation;
import dev.bazaar.orders.Order;
import dev.bazaar.orders.OrderService;
import dev.bazaar.payments.PaymentResult;
import dev.bazaar.payments.PaymentService;
import dev.bazaar.pricing.PricingContext;
import dev.bazaar.pricing.PricingService;
import dev.bazaar.pricing.Quote;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.stereotype.Service;

/**
 * Facade: one simple call, checkout(), over five modules (cart, pricing, inventory, orders,
 * payments). The controller knows only this class. The steps, in order:
 * price the cart, hold the stock, place the order, take the payment, then either confirm
 * everything or undo what was done.
 */
@Service
public class CheckoutFacade {

    private final CartService carts;
    private final PricingService pricing;
    private final InventoryService inventory;
    private final OrderService orders;
    private final PaymentService payments;
    private final IdempotencyStore idempotency = new IdempotencyStore();

    public CheckoutFacade(CartService carts, PricingService pricing, InventoryService inventory,
            OrderService orders, PaymentService payments) {
        this.carts = carts;
        this.pricing = pricing;
        this.inventory = inventory;
        this.orders = orders;
        this.payments = payments;
    }

    public CheckoutResult checkout(Long userId, CheckoutRequest request, String idempotencyKey) {
        if (idempotencyKey == null || idempotencyKey.isBlank()) {
            return doCheckout(userId, request);
        }
        String fingerprint = userId + "|" + request;
        return idempotency.once(userId + ":" + idempotencyKey, fingerprint, () -> doCheckout(userId, request));
    }

    private CheckoutResult doCheckout(Long userId, CheckoutRequest request) {
        Cart cart = carts.cartFor(userId);
        if (cart.isEmpty()) {
            throw new RuleViolation("The cart is empty");
        }
        Quote quote = pricing.quote(new PricingContext(
                cart.subtotal(), cart.itemCount(), request.tierOrRegular(), request.couponCode()));

        Reservation reservation = inventory.reserve(quantities(cart.lines()));
        Order order = orders.place(userId, newLines(cart.lines()), quote.totalDiscount(), request.shippingAddress());

        PaymentResult payment = payments.pay(order.id(), order.total(), request.method(), request.payer());
        if (!payment.approved()) {
            inventory.release(reservation.id());
            orders.cancel(order.id());
            return result(order, quote, null, "Payment failed: " + payment.message());
        }
        inventory.commit(reservation.id());
        orders.markPaid(order.id());
        carts.clear(userId);
        return result(order, quote, payment.reference(), "Order placed");
    }

    private static Map<Long, Integer> quantities(List<CartLine> lines) {
        Map<Long, Integer> wanted = new LinkedHashMap<>();
        lines.forEach(l -> wanted.put(l.productId(), l.quantity()));
        return wanted;
    }

    private static List<OrderService.NewLine> newLines(List<CartLine> lines) {
        return lines.stream()
                .map(l -> new OrderService.NewLine(l.productId(), l.name(), l.unitPrice(), l.quantity()))
                .toList();
    }

    private static CheckoutResult result(Order order, Quote quote, String reference, String message) {
        List<CheckoutResult.DiscountLine> discounts = quote.discounts().stream()
                .map(d -> new CheckoutResult.DiscountLine(d.label(), d.amount().amount()))
                .toList();
        return new CheckoutResult(order.id(), order.status(), quote.subtotal().amount(), discounts,
                order.total().amount(), reference, message);
    }
}
