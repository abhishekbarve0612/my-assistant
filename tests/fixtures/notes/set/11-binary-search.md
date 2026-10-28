# Binary search on the answer

## Classic binary search

Binary search finds a target in a sorted array by halving the search range each step, so it takes O(log n) comparisons. Writing mid as lo + (hi - lo) / 2 avoids integer overflow.

## Searching the answer space

Many problems ask for the smallest value that satisfies a condition, such as the minimum ship capacity that delivers all packages within D days. If the condition is monotonic, true for every value above some threshold, you can binary search over the possible answers and test each one.

## The check function

The work is in the check: for a candidate capacity, simulate loading packages day by day and count the days needed. The total cost is O(n log R), where R is the range of possible answers.

## Off-by-one errors

Decide whether hi is inclusive or exclusive and keep that invariant. When looking for the first true value, move hi to mid when the check passes and lo to mid + 1 when it fails.
