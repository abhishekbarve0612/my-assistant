package dev.bazaar.payments;

import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import org.springframework.stereotype.Component;

/**
 * Factory: hands out the gateway for a payment method. Spring passes in every
 * PaymentGateway bean, so adding a provider means adding one @Component class; nothing here
 * or in the callers changes.
 */
@Component
public class PaymentGatewayFactory {

    private final Map<PaymentMethod, PaymentGateway> gateways = new EnumMap<>(PaymentMethod.class);

    public PaymentGatewayFactory(List<PaymentGateway> all) {
        for (PaymentGateway gateway : all) {
            PaymentGateway previous = gateways.put(gateway.method(), gateway);
            if (previous != null) {
                throw new IllegalStateException("Two gateways for " + gateway.method());
            }
        }
    }

    public PaymentGateway forMethod(PaymentMethod method) {
        PaymentGateway gateway = gateways.get(method);
        if (gateway == null) {
            throw new UnsupportedPaymentMethodException(method);
        }
        return gateway;
    }
}
