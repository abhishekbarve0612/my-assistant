package dev.bazaar.users;

import dev.bazaar.common.NotFoundException;
import java.time.Clock;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Sign-up and lookup. The controller talks HTTP; this class owns the rules. */
@Service
public class UserService {

    private final UserRepository users;
    private final PasswordHasher hasher;
    private final Clock clock;

    public UserService(UserRepository users, PasswordHasher hasher, Clock clock) {
        this.users = users;
        this.hasher = hasher;
        this.clock = clock;
    }

    @Transactional
    public UserResponse register(RegisterUserRequest request) {
        String email = User.normalise(request.email());
        if (users.existsByEmail(email)) {
            throw new EmailTakenException(email);
        }
        User user = User.register(email, request.name(), hasher.hash(request.password()), clock.instant());
        return UserResponse.from(users.save(user));
    }

    @Transactional(readOnly = true)
    public UserResponse findById(Long id) {
        return users.findById(id)
                .map(UserResponse::from)
                .orElseThrow(() -> new NotFoundException("User", id));
    }
}
