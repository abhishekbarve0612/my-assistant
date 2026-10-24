package dev.bazaar.cart;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** The shopper is named by an X-User-Id header; real sign-in is left out on purpose. */
@RestController
@RequestMapping("/cart")
public class CartController {

    public record AddItem(@NotNull Long productId, @Min(1) @Max(10) int quantity) {
    }

    public record ChangeQuantity(@Min(0) @Max(10) int quantity) {
    }

    private final CartService carts;

    public CartController(CartService carts) {
        this.carts = carts;
    }

    @GetMapping
    public CartView view(@RequestHeader("X-User-Id") Long userId) {
        return CartView.of(carts.cartFor(userId));
    }

    @PostMapping("/items")
    public CartView add(@RequestHeader("X-User-Id") Long userId, @RequestBody AddItem item) {
        return CartView.of(carts.add(userId, item.productId(), item.quantity()));
    }

    @PutMapping("/items/{productId}")
    public CartView change(@RequestHeader("X-User-Id") Long userId, @PathVariable Long productId,
            @RequestBody ChangeQuantity change) {
        return CartView.of(carts.changeQuantity(userId, productId, change.quantity()));
    }
}
