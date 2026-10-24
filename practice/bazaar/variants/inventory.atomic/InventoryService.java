package dev.bazaar.inventory;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import org.springframework.stereotype.Service;

/**
 * Stock per product. Fine with one shopper at a time. With two checkouts running at once,
 * both can read "1 left", both pass the check, and both take it.
 */
@Service
public class InventoryService {

    private final Map<Long, Integer> stock = new HashMap<>();
    private final Map<String, Reservation> reservations = new HashMap<>();

    public void restock(Long productId, int quantity) {
        stock.put(productId, stock.getOrDefault(productId, 0) + quantity);
    }

    public int available(Long productId) {
        return stock.getOrDefault(productId, 0);
    }

    public Reservation reserve(Map<Long, Integer> wanted) {
        for (Map.Entry<Long, Integer> line : wanted.entrySet()) {
            int have = stock.getOrDefault(line.getKey(), 0);
            if (have < line.getValue()) {
                // Lines taken before this one stay taken.
                throw new OutOfStockException(line.getKey(), line.getValue(), have);
            }
            stock.put(line.getKey(), have - line.getValue());
        }
        Reservation reservation = new Reservation("res-" + UUID.randomUUID(), wanted);
        reservations.put(reservation.id(), reservation);
        return reservation;
    }

    public void release(String reservationId) {
        Reservation reservation = reservations.remove(reservationId);
        if (reservation != null) {
            reservation.quantities().forEach(this::restock);
        }
    }

    public void commit(String reservationId) {
        reservations.remove(reservationId);
    }
}
