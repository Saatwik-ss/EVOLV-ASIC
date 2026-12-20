"""Grammar for segmented unsigned adders. Every split denotes an interval boundary."""

import itertools
import json
from collections import Counter
from dataclasses import asdict, dataclass
from functools import lru_cache

MODES = ("chain", "look", "select")
RULES = ("left", "balanced", "power", "aligned", "right")


def check_width(n):
    if type(n) is not int or not 2 <= n <= 128:
        raise ValueError("width must be an integer from 2 to 128")


@dataclass(frozen=True)
class Genome:
    # Each entry is (exclusive end, internal carry rule, group split preference).
    segments: tuple[tuple[int, str, str], ...]
    edits: tuple[tuple[int, int, int], ...] = ()

    @property
    def width(self):
        return self.segments[-1][0]

    def check(self):
        prev = 0
        for end, mode, rule in self.segments:
            if type(end) is not int or end <= prev or mode not in MODES or rule not in RULES:
                raise ValueError("invalid segment")
            prev = end
        check_width(prev)
        seen = set()
        for lo, hi, cut in self.edits:
            if not all(type(v) is int for v in (lo, hi, cut)) or not 0 <= lo < cut < hi <= prev:
                raise ValueError("invalid interval")
            if (lo, hi) in seen:
                raise ValueError("duplicate interval override")
            seen.add((lo, hi))
        return self

    def dump(self):
        return json.dumps(asdict(self), separators=(",", ":"))

    @staticmethod
    def load(text):
        d = json.loads(text)
        if not isinstance(d, dict) or "segments" not in d or d.keys() - {"segments", "edits"}:
            raise ValueError("expected segments and optional edits")

        def triples(items):
            if not isinstance(items, list) or any(
                not isinstance(item, list) or len(item) != 3 for item in items
            ):
                raise ValueError("expected a list of triples")
            return tuple(map(tuple, items))

        return Genome(triples(d["segments"]), triples(d.get("edits", []))).check()


def baselines(n):
    check_width(n)

    def segments(step, mode, rule):
        return Genome(tuple((i, mode, rule) for i in range(step, n, step)) + ((n, mode, rule),))

    return {
        "ripple": segments(n, "chain", "left"),
        "dense_power": segments(1, "look", "power"),
        "aligned_tree": segments(1, "look", "aligned"),
        "balanced": segments(1, "look", "balanced"),
        "select4": segments(4, "select", "balanced"),
        "sparse4": segments(4, "chain", "aligned"),
    }


def sample(n, rng):
    check_width(n)
    seg = []
    end = 0
    while end < n:
        end = min(n, end + rng.randint(1, min(9, n)))
        seg.append((end, rng.choice(MODES), rng.choice(RULES)))
    return Genome(tuple(seg))


def mutate(parent, rng, other=None):
    if other is not None and other.width != parent.width:
        raise ValueError("parents must have the same width")
    seg = {i: (m, r) for i, m, r in parent.segments}
    n = parent.width
    edits = {(l, h): k for l, h, k in parent.edits}
    if other and rng.random() < 0.35:
        at = rng.randrange(1, n)
        seg = {i: v for i, v in seg.items() if i <= at}
        seg.update({i: (m, r) for i, m, r in other.segments if i > at})
    for _ in range(rng.randint(1, 3)):
        action = rng.randrange(4)
        if action == 0:
            pos = rng.randrange(1, n)
            if pos in seg:
                del seg[pos]
            else:
                seg[pos] = (rng.choice(MODES), rng.choice(RULES))
        elif action == 1:
            end = rng.choice(list(seg))
            seg[end] = (rng.choice(MODES), seg[end][1])
        elif action == 2:
            end = rng.choice(list(seg))
            seg[end] = (seg[end][0], rng.choice(RULES))
        else:
            hi = rng.choice([i for i in seg if i >= 2])
            lo = 0 if rng.random() < 0.75 else rng.randrange(hi - 1)
            edits[lo, hi] = rng.randrange(lo + 1, hi)
    return Genome(
        tuple((i, *seg[i]) for i in sorted(seg)),
        tuple((l, h, k) for (l, h), k in sorted(edits.items())),
    ).check()


class Graph:
    def __init__(self, n):
        self.n = n
        self.nodes = [("zero",), ("one",)] + [("input", i) for i in range(n * 2)]
        self.unique = {}
        self.outputs = []

    def gate(self, op, a, b):
        if op not in ("&", "|", "^"):
            raise ValueError(f"unknown gate {op}")
        a, b = sorted((a, b))
        if op == "&" and a < 2:
            return 0 if a == 0 else b
        if op == "|" and a < 2:
            return b if a == 0 else 1
        if op == "^" and a == 0:
            return b
        if a == b:
            return 0 if op == "^" else a
        key = (op, a, b)
        if key not in self.unique:
            self.unique[key] = len(self.nodes)
            self.nodes.append(key)
        return self.unique[key]

    def compact(self):
        result = Graph(self.n)

        @lru_cache(None)
        def visit(i):
            if i < 2 + 2 * self.n:
                return i
            op, a, b = self.nodes[i]
            return result.gate(op, visit(a), visit(b))

        result.outputs = [visit(i) for i in self.outputs]
        return result

    def key(self):
        return tuple(self.nodes), tuple(self.outputs)

    def features(self):
        counts = Counter()
        level = [0] * len(self.nodes)
        degree = Counter()
        span = [0, 0] + [j // 2 for j in range(self.n * 2)]
        wire = 0
        for i, entry in enumerate(self.nodes):
            if len(entry) != 3:
                continue
            op, a, b = entry
            counts[op] += 1
            degree.update((a, b))
            level[i] = 1 + max(level[a], level[b])
            wire += abs(span[a] - span[b])
            span.append(max(span[a], span[b]))
        levels = [level[x] for x in self.outputs]
        return [
            len(self.unique),
            *(counts[k] for k in "&|^"),
            max(levels),
            sum(levels),
            levels[-1],
            max(degree.values()),
            sum(v * v for v in degree.values()),
            sum(v > 2 for v in degree.values()),
            wire,
            sum(abs(x - y) for x, y in itertools.pairwise(levels)),
            *[sum(1 for x in level if x == i) for i in range(1, 7)],
        ]


def split_at(lo, hi, rule):
    """Choose an interior boundary of a nontrivial half-open interval."""
    if rule == "left":
        return hi - 1
    if rule == "right":
        return lo + 1
    if rule == "balanced":
        return (lo + hi) // 2
    power = 1 << ((hi - lo - 1).bit_length() - 1)
    if rule == "power":
        return hi - power
    if rule == "aligned":
        aligned = hi - (hi & -hi)
        return aligned if aligned > lo else lo + power
    raise ValueError(f"unknown split rule {rule}")


def build(genome):
    n = genome.check().width
    graph = Graph(n)
    g = graph.gate
    p = [g("^", 2 + 2 * i, 3 + 2 * i) for i in range(n)]
    gen = [g("&", 2 + 2 * i, 3 + 2 * i) for i in range(n)]
    edits = {(l, h): k for l, h, k in genome.edits}
    rules = [next(r for e, m, r in genome.segments if i < e) for i in range(n)]

    @lru_cache(None)
    def group(lo, hi):
        if hi == lo + 1:
            return gen[lo], p[lo]
        cut = edits.get((lo, hi))
        if cut is None:
            cut = split_at(lo, hi, rules[hi - 1])
        gl, pl = group(lo, cut)
        gh, ph = group(cut, hi)
        # Compose C_out = G | (P & C_in), lower interval first.
        return g("|", gh, g("&", ph, gl)), g("&", ph, pl)

    def step(i, c):
        return g("|", gen[i], g("&", p[i], c))

    start = 0
    for end, mode, _ in genome.segments:
        carry = group(0, start)[0] if start else 0
        local = carry
        low, high = 0, 1
        for i in range(start, end):
            if mode == "select" and start and i > start:
                v0, v1 = g("^", p[i], low), g("^", p[i], high)
                value = g("^", v0, g("&", carry, g("^", v0, v1)))
            else:
                if mode == "look" and i > start:
                    gg, pp = group(start, i)
                    local = g("|", gg, g("&", pp, carry))
                value = g("^", p[i], local)
            graph.outputs.append(value)
            local = step(i, local)
            low, high = step(i, low), step(i, high)
        start = end
    graph.outputs.append(group(0, n)[0])
    return graph.compact()
