package dev.bazaar.inventory;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Service;

/**
 * Stock per product, safe when many checkouts run at once. The check ("is there enough?") and
 * the change ("take it") happen together inside ConcurrentHashMap.compute, which runs
 * atomically for one key, so two shoppers can't both take the last item.
 */
@Service
public class InventoryService {

    private final Map<Long, Integer> stock = new ConcurrentHashMap<>();
    private final Map<String, Reservation> reservations = new ConcurrentHashMap<>();

    public void restock(Long productId, int quantity) {
        stock.merge(productId, quantity, Integer::sum);
    }

    public int available(Long productId) {
        return stock.getOrDefault(productId, 0);
    }

    /**
     * Holds every line or none. If one product runs short, what was already taken for this
     * reservation is put back before the exception leaves.
     */
    public Reservation reserve(Map<Long, Integer> wanted) {
        Map<Long, Integer> taken = new LinkedHashMap<>();
        try {
            for (Map.Entry<Long, Integer> line : wanted.entrySet()) {
                take(line.getKey(), line.getValue());
                taken.put(line.getKey(), line.getValue());
            }
        } catch (OutOfStockException e) {
            taken.forEach(this::putBack);
            throw e;
        }
        Reservation reservation = new Reservation("res-" + UUID.randomUUID(), new HashMap<>(taken));
        reservations.put(reservation.id(), reservation);
        return reservation;
    }

    /** Puts a reservation's stock back. Releasing twice does nothing the second time. */
    public void release(String reservationId) {
        Reservation reservation = reservations.remove(reservationId);
        if (reservation != null) {
            reservation.quantities().forEach(this::putBack);
        }
    }

    /** The sale went through: the stock stays taken and the reservation is forgotten. */
    public void commit(String reservationId) {
        reservations.remove(reservationId);
    }

    private void take(Long productId, int quantity) {
        stock.compute(productId, (id, current) -> {
            int have = current == null ? 0 : current;
            if (have < quantity) {
                throw new OutOfStockException(id, quantity, have);
            }
            return have - quantity;
        });
    }

    private void putBack(Long productId, int quantity) {
        stock.merge(productId, quantity, Integer::sum);
    }
}
