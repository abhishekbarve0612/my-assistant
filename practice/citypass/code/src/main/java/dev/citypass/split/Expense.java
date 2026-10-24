package dev.citypass.split;

import java.util.List;

/** Who paid, how much (in paise), and who shares it. `details` depends on the split kind. */
public record Expense(String description, String paidBy, long amountPaise, List<String> people, SplitKind kind,
        List<Long> details) {

    public Expense {
        people = List.copyOf(people);
        details = details == null ? List.of() : List.copyOf(details);
    }
}
