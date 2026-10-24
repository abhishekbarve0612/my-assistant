package dev.bazaar.payments;

import dev.bazaar.common.Money;

/** What checkout asks a gateway to do. `payer` is a card token, a UPI id or a wallet id. */
public record PaymentRequest(String orderId, Money amount, String payer) {
}
