# Java collections

## HashMap
A HashMap stores key-value pairs in buckets chosen by the key's hashCode. It makes no promise about iteration order. Two keys with the same bucket form a chain; since Java 8 a long chain becomes a balanced tree.

## LinkedHashMap
A LinkedHashMap keeps a doubly linked list through its entries, so it iterates in insertion order. With accessOrder set it iterates in access order, which is the basis of a simple LRU cache when removeEldestEntry is overridden.

## TreeMap
A TreeMap is a red-black tree. It keeps keys sorted by their natural order or a Comparator, and gives floorKey, ceilingKey and subMap in O(log n).
