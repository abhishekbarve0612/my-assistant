package dev.bazaar.users;

import java.time.Instant;

/** What a client sees of a user. Never the password hash. */
public record UserResponse(Long id, String email, String name, Instant createdAt) {

    // TODO(step 3): clients need to see the role too.

    public static UserResponse from(User user) {
        return new UserResponse(user.getId(), user.getEmail(), user.getName(), user.getCreatedAt());
    }
}
