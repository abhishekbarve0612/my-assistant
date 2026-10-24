package dev.citypass.split;

import java.util.Map;

/** Strategy: how an expense is shared. Returns each person's share in paise; shares add up to the amount. */
public interface SplitStrategy {

    SplitKind kind();

    Map<String, Long> shares(Expense expense);
}
