package dev.bazaar.payments;

import dev.bazaar.common.Money;
import org.springframework.stereotype.Service;

/**
 * Takes a payment for an order. It knows every gateway class by name, so a fourth provider
 * means a new constructor parameter, a new field and a new case here.
 */
@Service
public class PaymentService {

    private final CardGateway card;
    private final FastPayUpiGateway upi;
    private final WalletGateway wallet;

    public PaymentService(CardGateway card, FastPayUpiGateway upi, WalletGateway wallet) {
        this.card = card;
        this.upi = upi;
        this.wallet = wallet;
    }

    public PaymentResult pay(String orderId, Money amount, PaymentMethod method, String payer) {
        if (amount.isNegative()) {
            throw new IllegalArgumentException("amount can't be negative");
        }
        PaymentRequest request = new PaymentRequest(orderId, amount, payer);
        switch (method) {
            case CARD:
                return card.charge(request);
            case UPI:
                return upi.charge(request);
            case WALLET:
                return wallet.charge(request);
            default:
                throw new UnsupportedPaymentMethodException(method);
        }
    }
}
