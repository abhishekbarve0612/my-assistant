package dev.bazaar.gateway;

import java.time.Clock;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/** Chooses the limiter. Swapping algorithms is a one-line change here. */
@Configuration
public class RateLimitConfig {

    @Bean
    public RateLimiter checkoutLimiter(
            @Value("${bazaar.rate-limit.capacity}") int capacity,
            @Value("${bazaar.rate-limit.refill-per-second}") double refillPerSecond,
            Clock clock) {
        return new TokenBucketLimiter(capacity, refillPerSecond, clock);
    }
}
