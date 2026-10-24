package dev.citypass.alerts;

/** Command: an admin action as an object, so it can be logged and undone. */
public interface AlertCommand {

    void execute();

    void undo();

    String describe();
}
