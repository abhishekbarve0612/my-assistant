package dev.bazaar.pricing;

import dev.bazaar.common.Money;
import java.util.List;

public record Quote(Money subtotal, List<AppliedDiscount> discounts, Money total) {

    public Money totalDiscount() {
        return discounts.stream().map(AppliedDiscount::amount).reduce(Money.ZERO, Money::plus);
    }
}
