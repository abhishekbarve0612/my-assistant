package dev.bazaar.cache;

import java.util.Optional;

/** Finds a product's summary by id. Callers don't know whether it came from a cache. */
public interface ProductLookup {

    Optional<ProductSummary> find(Long id);
}
