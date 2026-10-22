# Algorithms notes

## Two pointers
On a sorted array, keep one pointer at each end and move the one that brings the sum closer to the target. It finds a pair in O(n) without extra space.

## Sliding window
Grow the window's right edge and shrink the left edge while the window breaks the rule. The longest substring without repeating characters uses a map from character to last index.

## Binary search on the answer
When a yes-or-no check is monotonic in a value, binary search over the value instead of the array: for example the smallest ship capacity that ships all packages within D days.
