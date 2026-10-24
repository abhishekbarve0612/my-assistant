"""The complexity budget: what a problem's input sizes allow, worked out from its constraint
lines, never estimated by a model.

A constraint line such as `1 <= nums.length <= 10^5` gives the largest input size; the budget
is the slowest growth rate whose step count for that size stays within about 2 x 10^8 simple
steps (roughly a second of Java), and the next slower one is what's too slow. Value ranges
add notes: negatives, an empty input, and sums that pass Java's int limit.

Text copied from a web page loses superscripts, so "10^5" can arrive as "105". For captured
or pasted problems, an upper bound of 103 to 109 is read as 10^3 to 10^9, and the budget says
it assumed so.
"""

from __future__ import annotations

import ast
import math
import operator
import re

STEPS_PER_SECOND = 2e8
INT_MAX = 2**31 - 1

# Slowest first: (name, steps for n, what it usually means).
CLASSES = (
    ("O(n!)", lambda n: math.factorial(min(n, 30)), "trying every order"),
    ("O(2^n)", lambda n: 2.0 ** min(n, 200), "every subset, backtracking, bitmask DP"),
    ("O(n^3)", lambda n: float(n) ** 3, "three nested loops, interval DP"),
    ("O(n^2)", lambda n: float(n) ** 2, "a double loop, 2D DP"),
    (
        "O(n log n)",
        lambda n: n * max(math.log2(n), 1.0),
        "sorting, a heap, binary search inside a loop",
    ),
    ("O(n)", lambda n: float(n), "one or two passes, two pointers, a hash map, a sliding window"),
    ("O(log n)", lambda n: max(math.log2(n), 1.0), "binary search, maths"),
)

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Pow: operator.pow,
}
_COMPARE = re.compile(r"\s*(<=|<|==|>=|>)\s*")


def _number(expr: str) -> float | None:
    """A bound such as "10^5", "2 * 10^4", "-2^31", "2^31 - 1" or "5000", or None."""
    text = expr.strip().replace(",", "").replace("×", "*").replace("−", "-")
    text = re.sub(r"(?<=\d)\s*[xX]\s*(?=\d)", "*", text)
    text = text.replace("^", "**")
    if not re.fullmatch(r"[0-9+\-*(). ]+", text) or not text.strip():
        return None
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return None

    def ev(node) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -ev(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            right = ev(node.right)
            if isinstance(node.op, ast.Pow) and right > 64:
                raise ValueError("too large")
            return _OPS[type(node.op)](ev(node.left), right)
        raise ValueError("not a number")

    try:
        return float(ev(tree))
    except (ValueError, OverflowError, TypeError):
        return None


def _kind(var: str) -> str:
    v = var.strip().lower()
    if re.search(r"length|size|number of|\bnodes\b|len\(", v):
        return "size"
    if re.fullmatch(r"[nmkq](\s*,\s*[nmkq])*", v):
        return "size"
    if "[" in v or re.search(r"\bval\b|\.val|target|value", v):
        return "value"
    return "other"


def read_constraints(lines: list[str], *, guess_powers: bool = False) -> list[dict]:
    """Each line that is a range: {line, variable, kind, low, high, assumed}."""
    found = []
    for line in lines:
        clean = line.replace("`", "").replace("≤", "<=").replace("≥", ">=").strip().rstrip(".")
        parts = _COMPARE.split(clean)
        # A chain "low <= var <= high" splits into [low, op, var, op, high].
        if len(parts) != 5 or parts[1] not in ("<=", "<") or parts[3] not in ("<=", "<"):
            continue
        low, var, high = _number(parts[0]), parts[2], _number(parts[4])
        if high is None:
            continue
        assumed = None
        if (
            guess_powers
            and "^" not in parts[4]
            and "*" not in parts[4]
            and re.fullmatch(r"10[3-9]", parts[4].strip())
        ):
            power = int(parts[4].strip()[2])
            assumed = (
                f"read {parts[4].strip()} as 10^{power} (the copied text lost the superscript)"
            )
            high = float(10**power)
        if parts[3] == "<":
            high -= 1
        found.append(
            {
                "line": line.strip(),
                "variable": var.strip(),
                "kind": _kind(var),
                "low": low,
                "high": high,
                "assumed": assumed,
            }
        )
    return found


def _count(value: float) -> str:
    if value < 1e4:
        return f"{value:,.0f}"
    power = math.floor(math.log10(value))
    lead = value / 10**power
    return f"10^{power}" if round(lead, 1) == 1.0 else f"{lead:.1f} x 10^{power}"


def _size_label(value: float) -> str:
    value = int(value)
    if value >= 1000 and math.log10(value).is_integer():
        return f"10^{int(math.log10(value))}"
    return f"{value:,}"


def budget(lines: list[str], *, guess_powers: bool = False) -> dict:
    """The budget for a problem's constraint lines. Without a size line it says so."""
    ranges = read_constraints(lines, guess_powers=guess_powers)
    sizes = [r for r in ranges if r["kind"] == "size" and r["high"] >= 1]
    values = [r for r in ranges if r["kind"] == "value"]
    result: dict = {
        "size": None,
        "fits": None,
        "fits_steps": None,
        "too_slow": None,
        "too_slow_steps": None,
        "usually": None,
        "notes": [],
        "assumed": [r["assumed"] for r in ranges if r["assumed"]],
        "ranges": ranges,
    }
    if not sizes:
        result["notes"].append(
            "No input-size line found, so no budget. Read the sizes off the problem."
        )
    else:
        largest = max(sizes, key=lambda r: r["high"])
        n = int(largest["high"])
        grid = [r for r in sizes if "," in r["variable"]]
        if grid:
            # "1 <= m, n <= 200" is a grid: the work grows with its cells.
            side = int(grid[0]["high"])
            n = max(n, side * side)
            result["notes"].append(
                f"A grid can be {side:,} x {side:,} = {side * side:,} cells,"
                " so n here counts cells."
            )
        result["size"] = {"n": n, "label": _size_label(n), "line": largest["line"]}
        steps = [(name, f(n), usually) for name, f, usually in CLASSES]
        fit = next(i for i, (_, s, _) in enumerate(steps) if s <= STEPS_PER_SECOND or i == 6)
        result["fits"], fits_steps, result["usually"] = steps[fit]
        result["fits_steps"] = _count(fits_steps)
        if fit > 0:
            result["too_slow"], slow, _ = steps[fit - 1]
            result["too_slow_steps"] = _count(slow)
        if largest["low"] is not None and largest["low"] <= 0:
            result["notes"].append("The input can be empty.")
    for r in values:
        low, high = r["low"], r["high"]
        if (low is not None and low < -INT_MAX - 1) or high > INT_MAX:
            result["notes"].append(f"{r['variable']} can pass Java's int range: use long.")
        elif result["size"] and max(abs(high), abs(low or 0)) * result["size"]["n"] > INT_MAX:
            total = max(abs(high), abs(low or 0)) * result["size"]["n"]
            result["notes"].append(
                f"A sum of {r['variable']} can reach {_count(total)}, past Java's int limit"
                " (2,147,483,647): use long for sums."
            )
        if low is not None and low < 0:
            result["notes"].append(f"{r['variable']} can be negative.")
    result["notes"] = list(dict.fromkeys(result["notes"]))
    return result


def render(b: dict) -> str:
    """One paragraph for a prompt or the problem panel."""
    if not b["size"]:
        lines = [b["notes"][0]] + b["notes"][1:]
        return " ".join(lines)
    text = f"Largest input n = {b['size']['label']} ({b['size']['line']})."
    text += (
        f" Fits in about a second: {b['fits']} or faster ({b['fits_steps']} steps),"
        f" usually {b['usually']}."
    )
    if b["too_slow"]:
        text += f" Too slow: {b['too_slow']} ({b['too_slow_steps']} steps)."
    if b["notes"]:
        text += " " + " ".join(b["notes"])
    if b["assumed"]:
        text += " Assumed: " + "; ".join(b["assumed"]) + "."
    return text
