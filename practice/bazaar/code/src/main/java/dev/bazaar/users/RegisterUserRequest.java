package dev.bazaar.users;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/** What a client sends to sign up. Validation runs before the controller method is called. */
public record RegisterUserRequest(
        @NotBlank @Email String email,
        @NotBlank @Size(max = 80) String name,
        @NotBlank @Size(min = 8, max = 100) String password) {
}
