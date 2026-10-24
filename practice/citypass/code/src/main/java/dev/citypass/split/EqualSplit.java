package dev.citypass.split;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Equal shares. The paise that don't divide evenly go one each to the first people. */
public final class EqualSplit implements SplitStrategy {

    @Override
    public SplitKind kind() {
        return SplitKind.EQUAL;
    }

    @Override
    public Map<String, Long> shares(Expense expense) {
        List<String> people = expense.people();
        long base = expense.amountPaise() / people.size();
        long left = expense.amountPaise() % people.size();
        Map<String, Long> shares = new LinkedHashMap<>();
        for (int i = 0; i < people.size(); i++) {
            shares.put(people.get(i), base + (i < left ? 1 : 0));
        }
        return shares;
    }
}
