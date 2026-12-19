import csv
from pathlib import Path
import random
import unittest
from architecture import *
from mapping import *
from prove import prove
import search

class Verification(unittest.TestCase):
    def test_exhaustive(self):
        rng = random.Random(392)
        for genome in list(baselines(5).values())+[sample(5,rng) for _ in range(4)]:
            g = build(genome)
            for target in ('nand2','lut3','lut4','lut6'):
                net = Net.parse(map_net(g,target).verilog())
                prove(net)
                for a,b in product(range(32),repeat=2):
                    self.assertEqual(net.simulate(a,b),a+b)
    def test_malformed(self):
        for genome in (Genome(((2,'chain','power'),),((0,2,2),)),
                       Genome(((3,'bad','left'),)),Genome(((4,'look','power'),(2,'chain','left')))):
            with self.assertRaises(ValueError):
                build(genome)
    def test_fault(self):
        net = lut(build(baselines(16)['select4']))
        idx = net.outputs[0]
        inputs,table = net.cells[idx]
        net.cells[idx] = inputs,table^1
        with self.assertRaises(ValueError):
            prove(net)
    def test_mutation(self):
        rng = random.Random(17)
        parent = sample(13,rng)
        for _ in range(32):
            parent = mutate(parent,rng,sample(13,rng))
            self.assertEqual(Genome.load(parent.dump()),parent)
            prove(lut(build(parent)))
    def test_volume(self):
        points = [(2,5),(5,2),(6,5),(2,5)]
        self.assertEqual(search.hv(points,(10,10)),55)
        self.assertEqual(search.hv(points,(4,4)),0)
    def test_deterministic(self):
        c = dict(seeds=[33],references={'lut4':[130,18]},width=8,budget=12,warm=8,pool=5)
        runs = [[],[]]
        for rows in runs:
            search.run(c,'lut4',33,'learned',{},rows)
        self.assertEqual(runs[0],runs[1])
    def test_saved(self):
        for path in Path('results').rglob('*.v'):
            net = Net.parse(path.read_text())
            prove(net)
            genome = Genome.load(path.with_suffix('.json').read_text())
            self.assertEqual(map_net(build(genome),path.parent.name).verilog(),net.verilog())
        for path in Path('results').rglob('observations.csv'):
            with path.open() as f:
                rows = list(csv.DictReader(f))
            config = json.loads((path.parent/'config.json').read_text()) if (path.parent/'config.json').exists() else None
            if not config: continue
            for seed,target in product(config['seeds'],config['references']):
                groups = [[r for r in rows if r['seed']==str(seed) and r['target']==target
                           and r['method']==m] for m in ['random','blind','learned']]
                for group in groups:
                    self.assertEqual(len(group),config['budget'])
                    self.assertEqual(len({r['genome'] for r in group}),len(group))
                    scores = [float(r['hv']) for r in group]
                    self.assertEqual(sorted(scores),scores)
                    self.assertEqual([r['genome'] for r in group[:config['warm']]],
                                     [r['genome'] for r in groups[0][:config['warm']]])
