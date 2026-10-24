package dev.citypass.alerts;

import java.util.ArrayDeque;
import java.util.Deque;
import java.util.Optional;

/** Runs commands and remembers them, newest on top, so the last one can be undone. */
public final class CommandHistory {

    private final Deque<AlertCommand> done = new ArrayDeque<>();

    public void run(AlertCommand command) {
        command.execute();
        done.push(command);
    }

    /** Undoes the most recent command; empty when there's nothing to undo. */
    public Optional<String> undo() {
        AlertCommand last = done.poll();
        if (last == null) {
            return Optional.empty();
        }
        last.undo();
        return Optional.of(last.describe());
    }

    public int size() {
        return done.size();
    }
}
