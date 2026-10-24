package dev.citypass.split;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.TreeMap;

/**
 * Net balance per person: positive means others owe them, negative means they owe. Every kind
 * of split is a case in one switch, so a new kind means editing this class.
 *
 * Main.java builds the ledger the strategy way (a list of strategies); it compiles again once
 * the refactor is done.
 */
public final class Ledger {

    private final Map<String, Long> balances = new TreeMap<>();

    public void add(Expense expense) {
        Map<String, Long> shares = new LinkedHashMap<>();
        switch (expense.kind()) {
            case EQUAL -> {
                long base = expense.amountPaise() / expense.people().size();
                long left = expense.amountPaise() % expense.people().size();
                for (int i = 0; i < expense.people().size(); i++) {
                    shares.put(expense.people().get(i), base + (i < left ? 1 : 0));
                }
            }
            case EXACT -> {
                if (expense.details().size() != expense.people().size()) {
                    throw new IllegalArgumentException("give one amount per person");
                }
                long sum = expense.details().stream().mapToLong(Long::longValue).sum();
                if (sum != expense.amountPaise()) {
                    throw new IllegalArgumentException("shares add up to " + sum + ", not " + expense.amountPaise());
                }
                for (int i = 0; i < expense.people().size(); i++) {
                    shares.put(expense.people().get(i), expense.details().get(i));
                }
            }
            case PERCENT -> {
                if (expense.details().size() != expense.people().size()) {
                    throw new IllegalArgumentException("give one percent per person");
                }
                long total = expense.details().stream().mapToLong(Long::longValue).sum();
                if (total != 100) {
                    throw new IllegalArgumentException("percents add up to " + total + ", not 100");
                }
                long given = 0;
                for (int i = 0; i < expense.people().size(); i++) {
                    long share = expense.amountPaise() * expense.details().get(i) / 100;
                    shares.put(expense.people().get(i), share);
                    given += share;
                }
                if (expense.amountPaise() - given != 0) {
                    shares.merge(expense.paidBy(), expense.amountPaise() - given, Long::sum);
                }
            }
        }
        balances.merge(expense.paidBy(), expense.amountPaise(), Long::sum);
        shares.forEach((person, share) -> balances.merge(person, -share, Long::sum));
    }

    public Map<String, Long> balances() {
        return Collections.unmodifiableMap(balances);
    }
}
