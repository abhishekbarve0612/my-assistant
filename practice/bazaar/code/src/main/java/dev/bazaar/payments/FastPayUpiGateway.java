package dev.bazaar.payments;

import dev.bazaar.payments.fastpay.FastPayClient;
import dev.bazaar.payments.fastpay.FastPayResponse;
import org.springframework.stereotype.Component;

/**
 * Adapter: makes the FastPay SDK look like one of our PaymentGateways. All translation
 * (rupees to paise, status codes to approved/declined) happens here and nowhere else.
 */
@Component
public class FastPayUpiGateway implements PaymentGateway {

    private final FastPayClient client = new FastPayClient();

    @Override
    public PaymentMethod method() {
        return PaymentMethod.UPI;
    }

    @Override
    public PaymentResult charge(PaymentRequest request) {
        FastPayResponse response = client.collect(request.payer(), request.amount().toPaise(), request.orderId());
        if ("S000".equals(response.statusCode())) {
            return PaymentResult.approved(response.utr());
        }
        return PaymentResult.declined(response.statusCode() + ": " + response.note());
    }
}
