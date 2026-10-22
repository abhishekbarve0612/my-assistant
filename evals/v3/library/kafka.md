# Kafka basics

## Partitions and ordering
Kafka keeps order only within a partition. Messages with the same key go to the same partition, so per-key order holds.

## Delivery guarantees
At-least-once is the default when consumers commit after processing. Exactly-once needs an idempotent producer and transactions, and the consumer must read with isolation.level read_committed.

## Consumer groups
Each partition is read by one consumer in a group at a time. Adding consumers beyond the number of partitions leaves some idle.
