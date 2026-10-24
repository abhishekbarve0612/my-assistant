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
import jakarta.validation.Valid;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RestController;

/**
 * Checkout, all in the controller: HTTP, five modules and the undo logic in one method.
 * Nothing else can reuse it (a phone app, a "buy again" button), and it's hard to read.
 */
@RestController
public class CheckoutController {

    private final CartService carts;
    private final PricingService pricing;
    private final InventoryService inventory;
    private final OrderService orders;
    private final PaymentService payments;

    public CheckoutController(CartService carts, PricingService pricing, InventoryService inventory,
            OrderService orders, PaymentService payments) {
        this.carts = carts;
        this.pricing = pricing;
        this.inventory = inventory;
        this.orders = orders;
        this.payments = payments;
    }

    @PostMapping("/checkout")
    public CheckoutResult checkout(
            @RequestHeader("X-User-Id") Long userId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody CheckoutRequest request) {
        Cart cart = carts.cartFor(userId);
        if (cart.isEmpty()) {
            throw new RuleViolation("The cart is empty");
        }
        Quote quote = pricing.quote(new PricingContext(
                cart.subtotal(), cart.itemCount(), request.tierOrRegular(), request.couponCode()));
        Map<Long, Integer> wanted = new LinkedHashMap<>();
        for (CartLine line : cart.lines()) {
            wanted.put(line.productId(), line.quantity());
        }
        Reservation reservation = inventory.reserve(wanted);
        List<OrderService.NewLine> lines = cart.lines().stream()
                .map(l -> new OrderService.NewLine(l.productId(), l.name(), l.unitPrice(), l.quantity()))
                .toList();
        Order order = orders.place(userId, lines, quote.totalDiscount(), request.shippingAddress());
        PaymentResult payment = payments.pay(order.id(), order.total(), request.method(), request.payer());
        List<CheckoutResult.DiscountLine> discounts = quote.discounts().stream()
                .map(d -> new CheckoutResult.DiscountLine(d.label(), d.amount().amount()))
                .toList();
        if (!payment.approved()) {
            inventory.release(reservation.id());
            orders.cancel(order.id());
            return new CheckoutResult(order.id(), order.status(), quote.subtotal().amount(), discounts,
                    order.total().amount(), null, "Payment failed: " + payment.message());
        }
        inventory.commit(reservation.id());
        orders.markPaid(order.id());
        carts.clear(userId);
        return new CheckoutResult(order.id(), order.status(), quote.subtotal().amount(), discounts,
                order.total().amount(), payment.reference(), "Order placed");
    }
}
