# Database notes

## B+tree indexes

Most relational indexes are B+trees: sorted keys in wide pages, with all values in the leaves and leaves linked for range scans. A lookup costs a handful of page reads because the tree is only three or four levels deep even for millions of rows. Every index also slows writes, since each insert updates every index on the table.

## Composite index order

An index on (country, city) helps queries that filter on country, or on country and city, but not on city alone: the leftmost column must be used. Put equality columns first and the range column last, because after a range condition the remaining columns can't narrow the scan.

## Isolation levels

Read committed stops dirty reads but lets a row change between two reads in one transaction. Repeatable read keeps the same rows stable for the whole transaction. Serializable behaves as if transactions ran one at a time, and may abort one of two conflicting transactions so it has to be retried.

## MVCC and row locks

With multi-version concurrency control, readers see a snapshot and never block writers. Writers still take row locks: two transactions updating the same row queue up, and a cycle of waits is a deadlock that the database breaks by aborting one. SELECT ... FOR UPDATE takes the lock early when you read in order to change.

## Sharding

Sharding splits a table across machines by a shard key. A good key spreads load evenly and keeps the rows one request needs on one shard. Queries that don't include the key have to ask every shard, and moving data when shards are added is the hard part.
