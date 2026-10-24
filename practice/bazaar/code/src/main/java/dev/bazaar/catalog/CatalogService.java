package dev.bazaar.catalog;

import dev.bazaar.common.NotFoundException;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@Transactional(readOnly = true)
public class CatalogService {

    private final ProductRepository products;

    public CatalogService(ProductRepository products) {
        this.products = products;
    }

    /** Only the filters that were given are applied; the database does the filtering and paging. */
    public Page<ProductResponse> search(ProductQuery query, Pageable page) {
        Specification<Product> spec = Specification.unrestricted();
        if (query.text() != null && !query.text().isBlank()) {
            spec = spec.and(ProductSpecs.nameContains(query.text()));
        }
        if (query.category() != null) {
            spec = spec.and(ProductSpecs.inCategory(query.category()));
        }
        if (query.minPrice() != null) {
            spec = spec.and(ProductSpecs.priceAtLeast(query.minPrice()));
        }
        if (query.maxPrice() != null) {
            spec = spec.and(ProductSpecs.priceAtMost(query.maxPrice()));
        }
        return products.findAll(spec, page).map(ProductResponse::from);
    }

    public Product get(Long id) {
        return products.findById(id).orElseThrow(() -> new NotFoundException("Product", id));
    }
}
