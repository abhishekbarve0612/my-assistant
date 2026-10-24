package dev.bazaar.users;

import java.time.Instant;

/** What a client sees of a user. Never the password hash. */
public record UserResponse(Long id, String email, String name, Role role, Instant createdAt) {

    public static UserResponse from(User user) {
        return new UserResponse(
                user.getId(), user.getEmail(), user.getName(), user.getRole(), user.getCreatedAt());
    }
}
