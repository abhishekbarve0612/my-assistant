package dev.bazaar.payments;

/**
 * Anything that can take money. Checkout and the payment service only ever see this
 * interface; which class is behind it is the factory's business.
 */
public interface PaymentGateway {

    PaymentMethod method();

    PaymentResult charge(PaymentRequest request);
}
