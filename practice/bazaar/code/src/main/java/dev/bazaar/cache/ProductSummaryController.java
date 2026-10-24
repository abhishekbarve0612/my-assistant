package dev.bazaar.cache;

import dev.bazaar.common.NotFoundException;
import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class ProductSummaryController {

    private final ProductLookup lookup;
    private final CachingProductLookup stats;

    public ProductSummaryController(ProductLookup lookup, CachingProductLookup stats) {
        this.lookup = lookup;
        this.stats = stats;
    }

    @GetMapping("/products/{id}/summary")
    public ProductSummary summary(@PathVariable Long id) {
        return lookup.find(id).orElseThrow(() -> new NotFoundException("Product", id));
    }

    @GetMapping("/cache/stats")
    public Map<String, Long> cacheStats() {
        return Map.of("hits", stats.hits(), "misses", stats.misses());
    }
}
