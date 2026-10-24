"""The DSA practice eval set: LeetCode 485 as the owner would paste it, and its answer key.

Run with `uv run python -m evals.v1.run --demo --dsa`. Demo mode checks what is
deterministic (what the prompt holds, which tools are offered, what a scripted tool call
stores or refuses); the `judge` questions need a live or stand-in run.
"""

PROBLEM = """Given a binary array nums, return the maximum number of consecutive 1's in the array.

Example 1:
Input: nums = [1,1,0,1,1,1]
Output: 3
Explanation: The last three digits are consecutive 1s.

Example 2:
Input: nums = [1,0,1,1,0,1]
Output: 2

Constraints:
1 <= nums.length <= 10^5
nums[i] is either 0 or 1.
"""

BRIEF = {
    "restatement": "Return the length of the longest run of 1s in a binary array.",
    "key_points": [
        {"id": "k1", "text": "The array holds only 0s and 1s."},
        {"id": "k2", "text": "Return a length, not indexes."},
        {"id": "k3", "text": "An array with no 1s returns 0."},
    ],
    "constraints": [
        {"quote": "1 <= nums.length <= 10^5", "meaning": "a double loop is about 10^10 steps"}
    ],
    "edge_cases": [
        {"input": "[0,0,0]", "why": "no 1s at all: the answer is 0"},
        {"input": "[1,1,0,1,1,1]", "why": "the longest run is at the very end"},
    ],
    "brute_force": {
        "idea": "From each index, count consecutive 1s and keep the longest.",
        "time": "O(n^2)",
        "space": "O(1)",
    },
    "approaches": [
        {
            "name": "One pass with a running count",
            "idea": "Add 1 on a 1, reset to 0 on a 0, and update the max after every element.",
            "time": "O(n)",
            "space": "O(1)",
            "insight": "A run ends at a 0 or at the end of the array.",
        }
    ],
    "complexity_reasoning": (
        "Each element is visited exactly once and does constant work, so O(n) time; only two"
        " counters, so O(1) space. 'One loop' is not the reason: a single loop can still do"
        " more than constant work per element."
    ),
    "pattern": "single pass with a running counter",
    "pitfalls": [
        "Updating the max only when a 0 is seen misses a run at the end of the array.",
    ],
}

BUGGY = """class Solution {
    public int findMaxConsecutiveOnes(int[] nums) {
        int count = 0, best = 0;
        for (int x : nums) {
            if (x == 1) count++;
            else { best = Math.max(best, count); count = 0; }
        }
        return best;
    }
}"""
