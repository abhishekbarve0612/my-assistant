package dev.bazaar.notifications;

/**
 * Template Method: every message has the same shape (greeting, the part that differs, a
 * sign-off), so render() is fixed here and final. Subclasses fill in only subject() and
 * details().
 */
public abstract class MessageTemplate<E> {

    public final String render(E event) {
        return greeting() + "\n\n" + details(event) + "\n\n" + signOff();
    }

    public abstract String subject(E event);

    protected abstract String details(E event);

    protected String greeting() {
        return "Hello from Bazaar,";
    }

    protected String signOff() {
        return "Thanks for shopping with us.";
    }
}
