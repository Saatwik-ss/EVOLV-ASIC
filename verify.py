"""Re-evaluate all saved observations or prove a circuit with an external SAT engine."""
import argparse
import csv
from pathlib import Path
import subprocess
import tempfile
from architecture import Genome,build
from mapping import Net
from prove import prove
from search import evaluate

def replay(folder):
    cache = {}
    count = 0
    for path in folder.rglob('observations.csv'):
        with path.open() as f:
            for row in csv.DictReader(f):
                key = row['genome'],row['target']
                if key not in cache:
                    cache[key] = evaluate(build(Genome.load(key[0])),key[1])
                assert cache[key]==tuple(int(row[k]) for k in ['cells','levels','fanout','proof_nodes'])
                count += 1
    assert count>0
    print(count,'verified records,',len(cache),'distinct genome/target pairs')

def sat(path):
    net = Net.parse(path.read_text())
    prove(net)
    n = net.n
    wrapper = f"""
module miter(input [{n-1}:0] a,b, output bad);
wire [{n}:0] y;
candidate c(a,b,y);
assign bad = y != ({{1'b0,a}} + {{1'b0,b}});
endmodule
"""
    with tempfile.TemporaryDirectory() as d:
        (Path(d)/'miter.v').write_text(net.verilog()+wrapper)
        subprocess.run(['yosys','-p','read_verilog miter.v; prep -top miter -flatten; sat -verify -prove bad 0'],
                       check=True,cwd=d)

if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--sat',type=Path)
    p.add_argument('--folder',type=Path,default=Path('results'))
    args = p.parse_args()
    sat(args.sat) if args.sat else replay(args.folder)
