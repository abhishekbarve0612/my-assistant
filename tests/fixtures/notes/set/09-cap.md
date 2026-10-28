# CAP and PACELC

## The CAP theorem

The CAP theorem says that when a network partition happens, a distributed data store must choose between consistency and availability. Consistency here means every read sees the latest write; availability means every request gets a non-error response.

## What it does not say

CAP is often misread as "pick two of three". Partitions are not optional in a real network, so the real choice is only made during a partition. Outside partitions, a system can be both consistent and available.

## PACELC

PACELC extends CAP: if there is a Partition, choose Availability or Consistency; Else, choose Latency or Consistency. DynamoDB and Cassandra are usually described as PA/EL, while systems such as Spanner are PC/EC.

## Some sources disagree

Some authors argue CAP's definitions are too narrow to classify real systems at all, and prefer to describe the exact consistency model, such as linearizable or causal.
