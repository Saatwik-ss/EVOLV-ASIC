"""Reduced ordered binary decision diagrams with interleaved input variables."""

from math import inf


class BDD:
    def __init__(self):
        # Terminal IDs 0 and 1 sort after every input variable.
        self.nodes = [(inf, 0, 0), (inf, 1, 1)]
        self.index = {}
        self.cache = {}

    def node(self, var, lo, hi):
        if lo == hi:
            return lo
        key = (var, lo, hi)
        if key not in self.index:
            self.index[key] = len(self.nodes)
            self.nodes.append(key)
        return self.index[key]

    def apply(self, table, args):
        """Shannon-expand the earliest variable used by any input function."""
        key = (table, args)
        if key in self.cache:
            return self.cache[key]
        var = min(self.nodes[i][0] for i in args)
        if var == inf:
            return table >> sum(i << k for k, i in enumerate(args)) & 1

        def branch(pos):
            return self.apply(
                table, tuple(self.nodes[i][pos] if self.nodes[i][0] == var else i for i in args)
            )

        result = self.node(var, branch(1), branch(2))
        self.cache[key] = result
        return result


def prove(net):
    """Return the BDD node count only if every output matches widened a+b."""
    b = BDD()
    refs = {0: 0, 1: 1}
    for j in range(net.n * 2):
        refs[j + 2] = b.node(j, 0, 1)
    for j, (inputs, table) in net.cells.items():
        refs[j] = b.apply(table, tuple(refs[i] for i in inputs))
    carry = 0
    expected = []
    for j in range(net.n):
        inputs = (refs[2 * j + 2], refs[2 * j + 3], carry)
        expected.append(b.apply(0x96, inputs))  # odd parity
        carry = b.apply(0xE8, inputs)  # majority
    expected.append(carry)
    if [refs[x] for x in net.outputs] != expected:
        raise ValueError("arithmetic equivalence failed")
    return len(b.nodes)
