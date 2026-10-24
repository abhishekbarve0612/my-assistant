package dev.bazaar;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/**
 * Bazaar: a small online shop. Each package under dev.bazaar is one module you can read on
 * its own: users, catalog, cart, pricing, payments, orders, inventory, notifications,
 * checkout, gateway (rate limiting) and cache. They meet in checkout.
 */
@SpringBootApplication
public class BazaarApplication {

    public static void main(String[] args) {
        SpringApplication.run(BazaarApplication.class, args);
    }
}
