package dev.citypass.split;

import java.util.Collections;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * Net balance per person: positive means others owe them, negative means they owe. The ledger
 * looks up the strategy for each expense's kind; it has no switch on the kind.
 */
public final class Ledger {

    private final Map<SplitKind, SplitStrategy> strategies = new EnumMap<>(SplitKind.class);
    private final Map<String, Long> balances = new TreeMap<>();

    public Ledger(List<SplitStrategy> strategies) {
        strategies.forEach(s -> this.strategies.put(s.kind(), s));
    }

    public void add(Expense expense) {
        SplitStrategy strategy = strategies.get(expense.kind());
        if (strategy == null) {
            throw new IllegalArgumentException("no strategy for " + expense.kind());
        }
        balances.merge(expense.paidBy(), expense.amountPaise(), Long::sum);
        strategy.shares(expense).forEach((person, share) -> balances.merge(person, -share, Long::sum));
    }

    public Map<String, Long> balances() {
        return Collections.unmodifiableMap(balances);
    }
}
