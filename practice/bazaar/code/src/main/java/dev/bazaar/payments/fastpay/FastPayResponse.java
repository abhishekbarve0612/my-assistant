package dev.bazaar.payments.fastpay;

/** FastPay's own answer. statusCode "S000" means success; anything else is an error code. */
public record FastPayResponse(String statusCode, String utr, String note) {
}
