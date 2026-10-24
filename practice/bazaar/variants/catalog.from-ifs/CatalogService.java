package dev.bazaar.catalog;

import dev.bazaar.common.NotFoundException;
import java.util.ArrayList;
import java.util.List;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@Transactional(readOnly = true)
public class CatalogService {

    private final ProductRepository products;

    public CatalogService(ProductRepository products) {
        this.products = products;
    }

    /**
     * Works, but loads every product into memory and filters in Java. With 50,000 products
     * this reads the whole table for every search, and each new filter adds another branch.
     */
    public Page<ProductResponse> search(ProductQuery query, Pageable page) {
        List<ProductResponse> matches = new ArrayList<>();
        for (Product product : products.findAll()) {
            if (query.text() != null && !query.text().isBlank()
                    && !product.getName().toLowerCase().contains(query.text().toLowerCase())) {
                continue;
            }
            if (query.category() != null && product.getCategory() != query.category()) {
                continue;
            }
            if (query.minPrice() != null && product.getPrice().amount().compareTo(query.minPrice()) < 0) {
                continue;
            }
            if (query.maxPrice() != null && product.getPrice().amount().compareTo(query.maxPrice()) > 0) {
                continue;
            }
            matches.add(ProductResponse.from(product));
        }
        matches.sort((a, b) -> a.name().compareTo(b.name()));
        int from = (int) Math.min(page.getOffset(), matches.size());
        int to = Math.min(from + page.getPageSize(), matches.size());
        return new PageImpl<>(matches.subList(from, to), page, matches.size());
    }

    public Product get(Long id) {
        return products.findById(id).orElseThrow(() -> new NotFoundException("Product", id));
    }
}
