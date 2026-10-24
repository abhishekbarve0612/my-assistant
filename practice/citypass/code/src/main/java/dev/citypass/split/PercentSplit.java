package dev.citypass.split;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Each person pays a percent, given in the same order as the people; the percents must add
 * up to 100. Rounding leftovers go to the person who paid, so shares still add up exactly.
 */
public final class PercentSplit implements SplitStrategy {

    @Override
    public SplitKind kind() {
        return SplitKind.PERCENT;
    }

    @Override
    public Map<String, Long> shares(Expense expense) {
        if (expense.details().size() != expense.people().size()) {
            throw new IllegalArgumentException("give one percent per person");
        }
        long total = expense.details().stream().mapToLong(Long::longValue).sum();
        if (total != 100) {
            throw new IllegalArgumentException("percents add up to " + total + ", not 100");
        }
        Map<String, Long> shares = new LinkedHashMap<>();
        long given = 0;
        for (int i = 0; i < expense.people().size(); i++) {
            long share = expense.amountPaise() * expense.details().get(i) / 100;
            shares.put(expense.people().get(i), share);
            given += share;
        }
        long leftover = expense.amountPaise() - given;
        if (leftover != 0) {
            shares.merge(expense.paidBy(), leftover, Long::sum);
        }
        return shares;
    }
}
