package dev.bazaar.payments;

import dev.bazaar.common.Money;
import org.springframework.stereotype.Service;

/** Takes a payment for an order. It never names a concrete gateway class. */
@Service
public class PaymentService {

    private final PaymentGatewayFactory gateways;

    public PaymentService(PaymentGatewayFactory gateways) {
        this.gateways = gateways;
    }

    public PaymentResult pay(String orderId, Money amount, PaymentMethod method, String payer) {
        if (amount.isNegative()) {
            throw new IllegalArgumentException("amount can't be negative");
        }
        PaymentGateway gateway = gateways.forMethod(method);
        return gateway.charge(new PaymentRequest(orderId, amount, payer));
    }
}
