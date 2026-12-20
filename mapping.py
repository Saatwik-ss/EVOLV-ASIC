"""Map graph to single-output LUTs or homogeneous two-input NAND cells."""

import re
from collections import Counter
from dataclasses import dataclass
from functools import cache
from operator import and_, or_, xor

from architecture import check_width

TARGETS = ("nand2", "lut3", "lut4", "lut5", "lut6")
OPERATORS = {"&": and_, "|": or_, "^": xor}
HEADER = re.compile(r"module candidate\(input wire \[(\d+):0\] a,b, output wire \[(\d+):0\] y\);")
CELL = re.compile(r"wire t(\d+) = (\d+)'h([a-f0-9]+) >> \{(t\d+(?:,t\d+){0,5})\};")
OUTPUT = re.compile(r"assign y\[(\d+)\] = t(\d+);")


@dataclass
class Net:
    n: int
    cells: dict[int, tuple[tuple[int, ...], int]]
    outputs: list[int]

    def metrics(self):
        """Count cells, output depth and maximum pin loads on any driver."""
        depth = {i: 0 for i in range(2 + 2 * self.n)}
        degree = Counter()
        for j, (inputs, table) in self.cells.items():
            depth[j] = 1 + max(depth[i] for i in inputs)
            degree.update(inputs)
        return len(self.cells), max(depth[i] for i in self.outputs), max(degree.values(), default=0)

    def verilog(self):
        n = self.n
        lines = [
            f"module candidate(input wire [{n - 1}:0] a,b, output wire [{n}:0] y);",
            "wire t0 = 1'b0;",
            "wire t1 = 1'b1;",
        ]
        for j in range(n):
            lines.extend([f"wire t{2 * j + 2} = a[{j}];", f"wire t{2 * j + 3} = b[{j}];"])
        for j, (inputs, table) in self.cells.items():
            idx = ",".join("t" + str(i) for i in reversed(inputs))
            lines.append(f"wire t{j} = {1 << len(inputs)}'h{table:x} >> {{{idx}}};")
        for j, i in enumerate(self.outputs):
            lines.append(f"assign y[{j}] = t{i};")
        return "\n".join(lines + ["endmodule", ""])

    @classmethod
    def parse(cls, src):
        """Accept only canonical emitted Verilog, including topological pin order."""
        src = src.replace("\r\n", "\n")
        lines = src.splitlines()
        header = HEADER.fullmatch(lines[0]) if lines else None
        if not header:
            raise ValueError("invalid candidate header")
        n = int(header[2])
        check_width(n)
        if int(header[1]) != n - 1 or len(lines) < 3 * n + 5:
            raise ValueError("inconsistent widths or incomplete module")
        cells = {}
        seen = set(range(2 * n + 2))
        for number, line in enumerate(lines[2 * n + 3 : -(n + 2)], 2 * n + 4):
            match = CELL.fullmatch(line)
            if not match:
                raise ValueError(f"invalid cell at line {number}")
            j, w, table = int(match[1]), int(match[2]), int(match[3], 16)
            ins = tuple(int(x[1:]) for x in reversed(match[4].split(",")))
            if j in seen or not seen.issuperset(ins):
                raise ValueError(f"duplicate driver or undefined input at line {number}")
            if w != 1 << len(ins) or table.bit_length() > w:
                raise ValueError(f"invalid truth table width at line {number}")
            cells[j] = ins, table
            seen.add(j)
        outputs = []
        for bit, line in enumerate(lines[-(n + 2) : -1]):
            match = OUTPUT.fullmatch(line)
            if not match or int(match[1]) != bit or int(match[2]) not in seen:
                raise ValueError(f"invalid output bit {bit}")
            outputs.append(int(match[2]))
        result = cls(n, cells, outputs)
        if result.verilog() != src:
            raise ValueError("noncanonical candidate source")
        return result

    def simulate(self, a, b):
        val = {0: 0, 1: 1}
        for j in range(self.n):
            val[2 * j + 2] = a >> j & 1
            val[2 * j + 3] = b >> j & 1
        for j, (inputs, table) in self.cells.items():
            address = sum(val[i] << k for k, i in enumerate(inputs))
            val[j] = table >> address & 1
        return sum(val[i] << k for k, i in enumerate(self.outputs))


def nand(graph):
    cells, ids = {}, {}
    first = 2 + 2 * graph.n
    mapped = list(range(first))

    def gate(a, b):
        key = tuple(sorted((a, b)))
        if key not in ids:
            idx = first + len(ids)
            cells[idx] = key, 7
            ids[key] = idx
        return ids[key]

    for op, left, right in graph.nodes[first:]:
        a, b = mapped[left], mapped[right]
        if op == "&":
            x = gate(a, b)
            out = gate(x, x)
        elif op == "|":
            out = gate(gate(a, a), gate(b, b))
        elif op == "^":
            x = gate(a, b)
            out = gate(gate(a, x), gate(b, x))
        else:
            raise ValueError(f"unknown gate {op}")
        mapped.append(out)
    return Net(graph.n, cells, [mapped[i] for i in graph.outputs])


def rank_cuts(graph, k, limit):
    """Keep each node's trivial cut followed by its best feasible implementations."""
    first = 2 + graph.n * 2
    cuts = [[frozenset([i])] for i in range(first)]
    depth, flow = [0] * first, [0] * first
    fan = Counter(i for _, a, b in graph.nodes[first:] for i in (a, b))

    def cost(leaves):
        ordered = tuple(sorted(leaves))
        return (
            1 + max(depth[i] for i in ordered),
            1 + sum(flow[i] / fan[i] for i in ordered),
            len(ordered),
            ordered,
        )

    for j, (_, a, b) in enumerate(graph.nodes[first:], first):
        pool = {union for x in cuts[a] for y in cuts[b] if len(union := x | y) <= k}
        ranked = sorted(pool, key=cost)[:limit]
        d, f, _, _ = cost(ranked[0])
        depth.append(d)
        flow.append(f)
        cuts.append([frozenset([j])] + ranked)
    return cuts


@cache
def leaf_tables(size):
    """Packed truth columns in ascending address order, least significant pin first."""
    return tuple(sum(((x >> p) & 1) << x for x in range(1 << size)) for p in range(size))


def cut_table(graph, root, leaves):
    bits = dict(zip(leaves, leaf_tables(len(leaves))))

    def truth(node):
        if node not in bits:
            op, a, b = graph.nodes[node]
            bits[node] = OPERATORS[op](truth(a), truth(b))
        return bits[node]

    return truth(root)


def lut(graph, k=4, limit=8):
    if type(k) is not int or type(limit) is not int or not 2 <= k <= 6 or limit < 1:
        raise ValueError("invalid LUT options")
    first = 2 + graph.n * 2
    cuts = rank_cuts(graph, k, limit)
    cells = {}

    def cover(j):
        if j < first or j in cells:
            return
        leaves = tuple(sorted(cuts[j][1]))
        for i in leaves:
            cover(i)
        cells[j] = leaves, cut_table(graph, j, leaves)

    for j in graph.outputs:
        cover(j)
    return Net(graph.n, cells, graph.outputs.copy())


def map_net(graph, target):
    if target == "nand2":
        return nand(graph)
    if target in TARGETS:
        return lut(graph, int(target[-1]))
    raise ValueError(target)
