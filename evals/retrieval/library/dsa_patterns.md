# DSA patterns

## Monotonic stack

A monotonic stack keeps elements in increasing or decreasing order and pops whatever the new element breaks. It answers next greater element and daily temperatures in one pass, O(n), because each element is pushed and popped at most once.

## Heaps for top-k

To keep the k largest items from a stream, hold a min-heap of size k and drop the smallest when it grows past k. That costs O(n log k) instead of sorting everything. Two heaps, a max-heap for the lower half and a min-heap for the upper half, give a running median.

## Union-find

Union-find tracks which items are in the same group. find follows parent links to the root, union joins two roots, and path compression with union by rank make both almost constant time. It counts connected components and detects a cycle when an edge joins two nodes already connected.

## Topological sort

A topological order lists a directed graph's nodes so every edge points forward, as in course prerequisites. Kahn's algorithm repeatedly removes nodes with no incoming edges; if nodes remain at the end, the graph has a cycle and no order exists.

## Prefix sums

A prefix sum array stores the running total, so the sum of any range is a difference of two entries. Counting subarrays that sum to k uses a hash map of prefix sums seen so far: at each index look up current minus k.
