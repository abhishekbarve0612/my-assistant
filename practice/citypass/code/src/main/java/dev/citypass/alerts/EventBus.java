package dev.citypass.alerts;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Publish/subscribe inside one process. Publishers name a topic, never a subscriber.
 * A subscriber that throws doesn't stop the others. Muted topics are dropped quietly.
 * CopyOnWriteArrayList lets a subscriber unsubscribe while a publish is going through the list.
 */
public final class EventBus {

    private final Map<String, List<Subscriber>> subscribers = new ConcurrentHashMap<>();
    private final Set<String> muted = ConcurrentHashMap.newKeySet();

    public Runnable subscribe(String topic, Subscriber subscriber) {
        subscribers.computeIfAbsent(topic, t -> new CopyOnWriteArrayList<>()).add(subscriber);
        return () -> subscribers.getOrDefault(topic, List.of()).remove(subscriber);
    }

    /** How many subscribers got it. */
    public int publish(Alert alert) {
        if (muted.contains(alert.topic())) {
            return 0;
        }
        int delivered = 0;
        for (Subscriber subscriber : subscribers.getOrDefault(alert.topic(), List.of())) {
            try {
                subscriber.receive(alert);
                delivered++;
            } catch (RuntimeException e) {
                System.err.println("subscriber failed on " + alert.topic() + ": " + e.getMessage());
            }
        }
        return delivered;
    }

    void mute(String topic) {
        muted.add(topic);
    }

    void unmute(String topic) {
        muted.remove(topic);
    }

    public boolean isMuted(String topic) {
        return muted.contains(topic);
    }
}
