"""Map graph to single-output LUTs or homogeneous two-input NAND cells."""
from dataclasses import dataclass
from collections import Counter
from itertools import product
import re

@dataclass
class Net:
    n: int
    cells: dict
    outputs: list

    def metrics(self):
        depth = {i:0 for i in range(2+2*self.n)}
        degree = Counter()
        for j,(inputs,table) in self.cells.items():
            depth[j] = 1+max(depth[i] for i in inputs)
            degree.update(inputs)
        return len(self.cells),max(depth[i] for i in self.outputs),max(degree.values())

    def verilog(self):
        n = self.n
        lines = [f'module candidate(input wire [{n-1}:0] a,b, output wire [{n}:0] y);',
                 "wire t0 = 1'b0;", "wire t1 = 1'b1;"]
        for j in range(n):
            lines.extend([f'wire t{2*j+2} = a[{j}];',f'wire t{2*j+3} = b[{j}];'])
        for j,(inputs,table) in self.cells.items():
            idx = ','.join('t'+str(i) for i in reversed(inputs))
            lines.append(f"wire t{j} = {1<<len(inputs)}'h{table:x} >> {{{idx}}};")
        for j,i in enumerate(self.outputs):
            lines.append(f'assign y[{j}] = t{i};')
        return '\n'.join(lines+['endmodule',''])

    @classmethod
    def parse(cls,src):
        lines = src.splitlines()
        n = int(re.search(r'output wire \[(\d+):0\] y',lines[0])[1])
        cells = {}
        seen = set(range(2*n+2))
        for line in lines[2*n+3:-(n+2)]:
            j,w,table,idx = re.fullmatch(r"wire t(\d+) = (\d+)'h([a-f0-9]+) >> \{(.*)\};",line).groups()
            ins = tuple(reversed([int(x[1:]) for x in idx.split(',')]))
            assert set(ins)<=seen and int(j) not in seen and int(w)==1<<len(ins)
            assert int(table,16)<(1<<int(w))
            cells[int(j)] = ins,int(table,16)
            seen.add(int(j))
        result = cls(n,cells,[int(line.split(' = t')[1][:-1]) for line in lines[-(n+2):-1]])
        assert result.verilog()==src
        return result

    def simulate(self,a,b):
        val = {0:0,1:1}
        for j in range(self.n):
            val[2*j+2] = a>>j&1
            val[2*j+3] = b>>j&1
        for j,(inputs,table) in self.cells.items():
            address = sum(val[i]<<k for k,i in enumerate(inputs))
            val[j] = table>>address&1
        return sum(val[i]<<k for k,i in enumerate(self.outputs))

def nand(graph):
    cells,ids = {},{}
    first = 2+2*graph.n
    mapped = list(range(first))
    def gate(a,b):
        key = tuple(sorted((a,b)))
        if key not in ids:
            idx = first+len(ids)
            cells[idx] = key,7
            ids[key] = idx
        return ids[key]
    for op,l,r in graph.nodes[first:]:
        a,b = mapped[l],mapped[r]
        if op=='&':
            x = gate(a,b)
            out = gate(x,x)
        elif op=='|':
            out = gate(gate(a,a),gate(b,b))
        else:
            x = gate(a,b)
            out = gate(gate(a,x),gate(b,x))
        mapped.append(out)
    return Net(graph.n,cells,[mapped[i] for i in graph.outputs])

def lut(graph,k=4,limit=8):
    if not 2<=k<=6 or limit<1:
        raise ValueError('invalid LUT options')
    first = 2+graph.n*2
    cuts = [[frozenset([i])] for i in range(first)]
    depth,flow = [0]*first,[0]*first
    fan = Counter(i for _,a,b in graph.nodes[first:] for i in (a,b))
    for j,(_,a,b) in enumerate(graph.nodes[first:],first):
        pool = {x|y for x in cuts[a] for y in cuts[b] if len(x|y)<=k}
        def cost(leaves):
            return (1+max(depth[i] for i in leaves),
                    1+sum(flow[i]/fan[i] for i in sorted(leaves)),
                    len(leaves),tuple(sorted(leaves)))
        ranked = sorted(pool,key=cost)[:limit]
        d,f,_,_ = cost(ranked[0])
        depth.append(d)
        flow.append(f)
        cuts.append([frozenset([j])]+ranked)
    cells = {}
    def cover(j):
        if j<first or j in cells:
            return
        leaves = tuple(sorted(cuts[j][1]))
        for i in leaves:
            cover(i)
        bits = {i:sum(((x>>p)&1)<<x for x in range(1<<len(leaves))) for p,i in enumerate(leaves)}
        def truth(node):
            if node not in bits:
                op,a,b = graph.nodes[node]
                v,w = truth(a),truth(b)
                bits[node] = (v&w) if op=='&' else (v|w) if op=='|' else v^w
            return bits[node]
        cells[j] = leaves,truth(j)
    for j in graph.outputs:
        cover(j)
    return Net(graph.n,cells,graph.outputs)

def map_net(graph,target):
    if target=='nand2':
        return nand(graph)
    if target in ('lut3','lut4','lut5','lut6'):
        return lut(graph,int(target[-1]))
    raise ValueError(target)
