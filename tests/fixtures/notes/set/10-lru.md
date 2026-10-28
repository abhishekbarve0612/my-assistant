# Designing an LRU cache

## The requirement

A least recently used cache evicts the entry that has not been read or written for the longest time once it is full. Both get and put should run in O(1) time.

## Hash map plus doubly linked list

The usual design pairs a hash map from key to node with a doubly linked list ordered by recency. A get moves the node to the front; a put inserts at the front and, when the cache is over capacity, removes the node at the back and deletes its key from the map.

## Java shortcut

Java's LinkedHashMap with accessOrder set to true keeps entries in access order, and overriding removeEldestEntry turns it into an LRU cache in a few lines.

## Pitfalls

Forgetting to update the map when evicting leaves stale keys behind. In a concurrent setting a single lock around both structures is simplest; finer locking is hard to get right.
