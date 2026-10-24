package dev.bazaar.cache;

import java.util.Optional;
import java.util.concurrent.atomic.AtomicLong;
import org.springframework.context.annotation.Primary;
import org.springframework.stereotype.Component;

/**
 * Proxy: the same interface as DbProductLookup, standing in front of it. Hits come from the
 * LRU cache; misses go to the database and are remembered. @Primary makes Spring inject this
 * one wherever a ProductLookup is asked for. Misses for unknown ids aren't cached.
 */
@Primary
@Component
public class CachingProductLookup implements ProductLookup {

    private final ProductLookup source;
    private final LruCache<Long, ProductSummary> cache = new LruCache<>(100);
    private final AtomicLong hits = new AtomicLong();
    private final AtomicLong misses = new AtomicLong();

    public CachingProductLookup(DbProductLookup source) {
        this.source = source;
    }

    @Override
    public Optional<ProductSummary> find(Long id) {
        synchronized (cache) {
            Optional<ProductSummary> cached = cache.get(id);
            if (cached.isPresent()) {
                hits.incrementAndGet();
                return cached;
            }
        }
        misses.incrementAndGet();
        Optional<ProductSummary> loaded = source.find(id);
        loaded.ifPresent(summary -> {
            synchronized (cache) {
                cache.put(id, summary);
            }
        });
        return loaded;
    }

    public long hits() {
        return hits.get();
    }

    public long misses() {
        return misses.get();
    }
}
