# System design notes

## Load balancing

A load balancer spreads requests across servers. Round robin is simple; least connections suits requests of uneven length. Health checks take a failing server out of rotation. Sticky sessions pin a user to a server but make scaling and failover harder, so keep servers stateless where you can.

## Consistent hashing

Consistent hashing places servers and keys on a ring, and each key goes to the next server clockwise. Adding or removing a server moves only the keys next to it, about 1/n of them, instead of almost all keys as with hash mod n. Virtual nodes give each server many points on the ring to even out the load.

## Rate limiting with a token bucket

A token bucket refills at a fixed rate up to a capacity; each request takes a token or is rejected. Capacity sets the burst size and the refill rate sets the long-run limit. A sliding window counter is the usual alternative when bursts must be capped strictly.

## Idempotency keys

Clients retry when a response is lost, so a payment endpoint can see the same request twice. The client sends an idempotency key, and the server stores the result under that key and returns it again on a repeat instead of charging twice.

## Retries with backoff and jitter

Retrying immediately after a failure can turn a short outage into a retry storm. Exponential backoff doubles the wait each attempt, jitter randomises it so clients don't retry in lockstep, and a retry budget caps the share of traffic that may be retries.
