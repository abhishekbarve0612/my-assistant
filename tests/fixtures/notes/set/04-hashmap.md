# How Java's HashMap works

## Buckets and hashing

A HashMap stores entries in an array of buckets. The key's hashCode is spread by XOR-ing the high 16 bits into the low 16 bits, and the bucket index is that value AND (capacity - 1). Capacity is always a power of two, which is why the AND works as a fast modulo.

## Collisions

Keys that land in the same bucket are kept in a linked list. Since Java 8, a bucket with more than 8 entries is turned into a red-black tree once the table has at least 64 buckets, so lookups in a crowded bucket stay O(log n) instead of O(n).

## Resizing

The default capacity is 16 and the default load factor is 0.75, so the map resizes when it holds more than 12 entries. Resizing doubles the capacity and moves each entry either to the same index or to index plus the old capacity.

## Equality rules

If two keys are equal according to equals, they must return the same hashCode. Mutating a key after inserting it can make the entry impossible to find. HashMap is not thread-safe; use ConcurrentHashMap when several threads write.
