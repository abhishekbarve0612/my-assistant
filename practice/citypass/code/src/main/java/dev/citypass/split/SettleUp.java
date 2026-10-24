package dev.citypass.split;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.PriorityQueue;

/**
 * Turns balances into a short list of payments. Greedy: the biggest debtor pays the biggest
 * creditor as much as they can, and whoever still has a balance goes back in the queue. At
 * most n - 1 transfers. (The true minimum is NP-hard; this is the usual interview answer.)
 */
public final class SettleUp {

    private record Party(String name, long amount) {
    }

    public List<Transfer> simplify(Map<String, Long> balances) {
        Comparator<Party> biggestFirst = Comparator.comparingLong(Party::amount).reversed();
        PriorityQueue<Party> creditors = new PriorityQueue<>(biggestFirst);
        PriorityQueue<Party> debtors = new PriorityQueue<>(biggestFirst);
        balances.forEach((name, balance) -> {
            if (balance > 0) {
                creditors.add(new Party(name, balance));
            } else if (balance < 0) {
                debtors.add(new Party(name, -balance));
            }
        });
        List<Transfer> transfers = new ArrayList<>();
        while (!creditors.isEmpty() && !debtors.isEmpty()) {
            Party creditor = creditors.poll();
            Party debtor = debtors.poll();
            long paid = Math.min(creditor.amount(), debtor.amount());
            transfers.add(new Transfer(debtor.name(), creditor.name(), paid));
            if (creditor.amount() > paid) {
                creditors.add(new Party(creditor.name(), creditor.amount() - paid));
            }
            if (debtor.amount() > paid) {
                debtors.add(new Party(debtor.name(), debtor.amount() - paid));
            }
        }
        return transfers;
    }
}
