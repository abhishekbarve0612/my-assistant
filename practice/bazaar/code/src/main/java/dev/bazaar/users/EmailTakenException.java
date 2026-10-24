package dev.bazaar.users;

import dev.bazaar.common.RuleViolation;

public class EmailTakenException extends RuleViolation {

    public EmailTakenException(String email) {
        super("An account with " + email + " already exists");
    }
}
