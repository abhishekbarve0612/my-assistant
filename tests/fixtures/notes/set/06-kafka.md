# Kafka partitions and consumer groups

## Topics are split into partitions

A Kafka topic is divided into partitions, and each partition is an ordered, append-only log. Ordering is guaranteed only within a partition, not across the whole topic. Messages with the same key always go to the same partition.

## Consumer groups

Consumers that share a group id split the partitions between them: each partition is read by exactly one consumer in the group. If a group has more consumers than partitions, the extra consumers sit idle. Adding partitions later changes which partition a key maps to.

## Offsets

Each consumer tracks its position in a partition as an offset. Committing an offset after processing gives at-least-once delivery; committing before processing risks losing messages if the consumer crashes.

## Replication

Each partition has one leader and several follower replicas. With acks=all, a write is acknowledged only after all in-sync replicas have it. A replication factor of 3 with min.insync.replicas=2 tolerates one broker failure without losing acknowledged writes.
