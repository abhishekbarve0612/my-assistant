package dev.bazaar.payments;

import java.util.UUID;
import org.springframework.stereotype.Component;

/** Pretend card processor: declines tokens that start with "bad-". */
@Component
public class CardGateway implements PaymentGateway {

    @Override
    public PaymentMethod method() {
        return PaymentMethod.CARD;
    }

    @Override
    public PaymentResult charge(PaymentRequest request) {
        if (request.payer().startsWith("bad-")) {
            return PaymentResult.declined("card declined");
        }
        return PaymentResult.approved("card-" + UUID.randomUUID());
    }
}
