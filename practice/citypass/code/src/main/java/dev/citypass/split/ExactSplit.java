package dev.citypass.split;

import java.util.LinkedHashMap;
import java.util.Map;

/** Each person's share is given in paise, in the same order as the people. They must add up. */
public final class ExactSplit implements SplitStrategy {

    @Override
    public SplitKind kind() {
        return SplitKind.EXACT;
    }

    @Override
    public Map<String, Long> shares(Expense expense) {
        if (expense.details().size() != expense.people().size()) {
            throw new IllegalArgumentException("give one amount per person");
        }
        long sum = expense.details().stream().mapToLong(Long::longValue).sum();
        if (sum != expense.amountPaise()) {
            throw new IllegalArgumentException("shares add up to " + sum + ", not " + expense.amountPaise());
        }
        Map<String, Long> shares = new LinkedHashMap<>();
        for (int i = 0; i < expense.people().size(); i++) {
            shares.put(expense.people().get(i), expense.details().get(i));
        }
        return shares;
    }
}
