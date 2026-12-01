"""Look up practice problems without fetching pages or trusting model-generated URLs."""

import json
import re

from assistant.core.contracts import OwnerContext
from assistant.core.db import Database
from assistant.dsa.leetcode import HOST

# Public LeetCode problem pages, keyed by their canonical slugs. The topics give the
# coach a way to choose a prerequisite or transfer exercise without reading statements.
_CATALOG = (
    ("two-sum", "Two Sum", "Easy", "arrays, hash maps"),
    ("valid-anagram", "Valid Anagram", "Easy", "strings, hash maps"),
    ("contains-duplicate", "Contains Duplicate", "Easy", "arrays, hash maps"),
    ("group-anagrams", "Group Anagrams", "Medium", "strings, hash maps"),
    ("product-of-array-except-self", "Product of Array Except Self", "Medium", "prefix sums"),
    ("maximum-subarray", "Maximum Subarray", "Medium", "arrays, dynamic programming"),
    ("valid-palindrome", "Valid Palindrome", "Easy", "strings, two pointers"),
    ("3sum", "3Sum", "Medium", "arrays, sorting, two pointers"),
    ("best-time-to-buy-and-sell-stock", "Best Time to Buy and Sell Stock", "Easy", "arrays"),
    (
        "longest-substring-without-repeating-characters",
        "Longest Substring Without Repeating Characters",
        "Medium",
        "strings, sliding window, hash maps",
    ),
    ("sliding-window-maximum", "Sliding Window Maximum", "Hard", "sliding window, deque"),
    ("binary-search", "Binary Search", "Easy", "arrays, binary search"),
    ("search-in-rotated-sorted-array", "Search in Rotated Sorted Array", "Medium", "binary search"),
    (
        "find-minimum-in-rotated-sorted-array",
        "Find Minimum in Rotated Sorted Array",
        "Medium",
        "binary search",
    ),
    ("valid-parentheses", "Valid Parentheses", "Easy", "strings, stacks"),
    ("daily-temperatures", "Daily Temperatures", "Medium", "monotonic stack"),
    ("largest-rectangle-in-histogram", "Largest Rectangle in Histogram", "Hard", "monotonic stack"),
    ("reverse-linked-list", "Reverse Linked List", "Easy", "linked lists"),
    ("merge-two-sorted-lists", "Merge Two Sorted Lists", "Easy", "linked lists"),
    ("linked-list-cycle", "Linked List Cycle", "Easy", "linked lists, two pointers"),
    ("invert-binary-tree", "Invert Binary Tree", "Easy", "trees, DFS"),
    ("maximum-depth-of-binary-tree", "Maximum Depth of Binary Tree", "Easy", "trees, DFS"),
    (
        "binary-tree-level-order-traversal",
        "Binary Tree Level Order Traversal",
        "Medium",
        "trees, BFS",
    ),
    ("validate-binary-search-tree", "Validate Binary Search Tree", "Medium", "trees, DFS"),
    (
        "kth-largest-element-in-an-array",
        "Kth Largest Element in an Array",
        "Medium",
        "heaps, arrays",
    ),
    ("top-k-frequent-elements", "Top K Frequent Elements", "Medium", "heaps, hash maps"),
    ("subsets", "Subsets", "Medium", "backtracking"),
    ("combination-sum", "Combination Sum", "Medium", "backtracking"),
    ("number-of-islands", "Number of Islands", "Medium", "graphs, BFS, DFS"),
    ("course-schedule", "Course Schedule", "Medium", "graphs, topological sort"),
    ("network-delay-time", "Network Delay Time", "Medium", "graphs, shortest paths, heaps"),
    ("climbing-stairs", "Climbing Stairs", "Easy", "dynamic programming"),
    ("house-robber", "House Robber", "Medium", "dynamic programming"),
    ("coin-change", "Coin Change", "Medium", "dynamic programming"),
    (
        "longest-increasing-subsequence",
        "Longest Increasing Subsequence",
        "Medium",
        "dynamic programming",
    ),
    ("edit-distance", "Edit Distance", "Medium", "dynamic programming, strings"),
    ("merge-intervals", "Merge Intervals", "Medium", "intervals, sorting"),
    ("jump-game", "Jump Game", "Medium", "greedy, dynamic programming"),
)

_DSA = re.compile(
    r"\b(?:dsa|leet\s*code|data structures?|coding interviews?|algorithmic problem.solving|"
    r"binary search|dynamic programming|linked lists?|backtracking|binary trees?|hash maps?|"
    r"sliding windows?|two pointers|depth.first search|breadth.first search|bfs|dfs)\b",
    re.IGNORECASE,
)
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_URL = re.compile(r"[a-z][a-z0-9+.-]*://|\bwww\.|\bleetcode\.(?:com|cn)/", re.IGNORECASE)
_CATALOG_DETAILS = {row[0]: row[1:] for row in _CATALOG}


def is_dsa_direction(track: dict) -> bool:
    return bool(_DSA.search(f"{track['title']} {track['goal']}"))


def is_legacy_auto_proposal(step: dict) -> bool:
    return (
        step["state"] == "proposed"
        and not step.get("source_id")
        and not step.get("generated_for")
        and bool(step.get("why_now"))
    )


def catalog_details(slug: str) -> tuple[str, str, str] | None:
    return _CATALOG_DETAILS.get(slug)


def practice_candidates(
    db: Database, ctx: OwnerContext, track: dict, curated: list[dict] | None = None,
) -> dict[str, dict]:
    candidates = {item["id"]: dict(item) for item in curated[:60]} if curated else {
        slug: {"id": slug, "title": title, "difficulty": difficulty, "topics": topics}
        for slug, title, difficulty, topics in _CATALOG
    }
    if not track.get("workspace_id"):
        return candidates

    # Titles and observed session activity are enough. Do not read statements, notes or code.
    with db.read() as conn:
        prior = conn.execute(
            """SELECT p.slug, p.title, p.difficulty, p.tags_json,
                      MAX(s.created_at) AS last_practiced,
                      COUNT(DISTINCT s.id) AS practice_sessions
               FROM dsa_problems p
               JOIN dsa_sessions s ON s.owner_id = p.owner_id AND s.problem_id = p.id
               JOIN workspaces w ON w.id = s.workspace_id AND w.owner_id = s.owner_id
               WHERE p.owner_id = ? AND w.id = ? AND w.archived_at IS NULL AND w.personal = 0
                 AND p.origin = 'leetcode' AND p.premium = 0 AND p.slug IS NOT NULL
               GROUP BY p.id ORDER BY last_practiced DESC, p.slug LIMIT 16""",
            (ctx.owner_id, track["workspace_id"]),
        ).fetchall()
    for row in prior:
        slug = row["slug"]
        if not _SLUG.fullmatch(slug) or row["difficulty"] not in {"Easy", "Medium", "Hard"}:
            continue
        if slug not in candidates:
            if curated:
                continue
            candidates[slug] = {
                "id": slug,
                "title": row["title"],
                "difficulty": row["difficulty"],
                "topics": ", ".join(json.loads(row["tags_json"])),
            }
        candidates[slug].update(
            last_practiced=row["last_practiced"], practice_sessions=row["practice_sessions"]
        )
    return candidates


def resolve_problems(step: dict, candidates: dict[str, dict], minutes: int) -> list[dict] | None:
    text_fields = ("title", "why_now", "finish_condition", "smaller_version")
    if step["minutes"] > minutes or any(_URL.search(step[key]) for key in text_fields):
        return None
    resolved = []
    selected = set()
    for item in step.get("problems", []):
        slug = item["id"]
        problem = candidates.get(slug)
        if problem is None or slug in selected:
            return None
        selected.add(slug)
        resolved.append(
            {
                "title": problem["title"],
                "difficulty": problem["difficulty"],
                "minutes": item["minutes"],
                "url": problem.get("url", f"https://{HOST}/problems/{slug}/"),
            }
        )
    if sum(item["minutes"] for item in resolved) > step["minutes"]:
        return None
    return resolved
