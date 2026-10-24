package dev.bazaar.users;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;

/**
 * A registered shopper. No public setters: a user is created through {@link #register} and
 * changed only through methods that keep its rules (an email is stored lower-case).
 */
@Entity
@Table(name = "users")
public class User {

    @Id
    @GeneratedValue
    private Long id;

    @Column(nullable = false, unique = true)
    private String email;

    @Column(nullable = false)
    private String name;

    @Column(nullable = false)
    private String passwordHash;

    @Column(nullable = false)
    private Instant createdAt;

    // TODO(step 2): every user has a role. New users are customers; promoteToAdmin() makes
    // one an admin. Store it by name, not by position.

    protected User() {
        // for JPA
    }

    private User(String email, String name, String passwordHash, Instant createdAt) {
        this.email = email;
        this.name = name;
        this.passwordHash = passwordHash;
        this.createdAt = createdAt;
    }

    public static User register(String email, String name, String passwordHash, Instant now) {
        return new User(normalise(email), name.strip(), passwordHash, now);
    }

    public static String normalise(String email) {
        return email.strip().toLowerCase();
    }

    public Long getId() {
        return id;
    }

    public String getEmail() {
        return email;
    }

    public String getName() {
        return name;
    }

    public String getPasswordHash() {
        return passwordHash;
    }

    public Instant getCreatedAt() {
        return createdAt;
    }
}
