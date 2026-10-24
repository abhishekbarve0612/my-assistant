package dev.bazaar.payments;

import dev.bazaar.common.Money;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Component;

/** An in-house wallet with a balance per wallet id. New wallets start with ₹5,000. */
@Component
public class WalletGateway implements PaymentGateway {

    private final Map<String, Money> balances = new ConcurrentHashMap<>();

    @Override
    public PaymentMethod method() {
        return PaymentMethod.WALLET;
    }

    @Override
    public synchronized PaymentResult charge(PaymentRequest request) {
        Money balance = balances.getOrDefault(request.payer(), Money.of(5000));
        if (balance.compareTo(request.amount()) < 0) {
            return PaymentResult.declined("not enough in the wallet");
        }
        balances.put(request.payer(), balance.minus(request.amount()));
        return PaymentResult.approved("wallet-" + UUID.randomUUID());
    }
}
