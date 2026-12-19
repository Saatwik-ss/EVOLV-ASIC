"""Budgeted exploration over circuit DAGs with exact two-objective hypervolume."""
import argparse
import csv
import json
import math
import random
import statistics
from pathlib import Path
import numpy as np
from architecture import Genome,baselines,build,sample,mutate
from mapping import Net,map_net
from prove import prove

def front(points):
    best = float('inf')
    answer = []
    for i in sorted(range(len(points)),key=lambda i:tuple(points[i])):
        if points[i][1]<best:
            answer.append(i)
            best = points[i][1]
    return answer

def hv(points,ref):
    height = ref[1]
    total = 0.
    for i in front(points):
        x,y = points[i]
        if x<ref[0] and y<height:
            total += (ref[0]-x)*(height-y)
            height = y
    return total

def predict(x,y,pool,rng,models=12):
    """Pairs bootstrap over graph descriptors, with ridge regularization."""
    x,y,pool = map(lambda v:np.asarray(v,dtype=float),(x,y,pool))
    mu,scale = x.mean(0),x.std(0).clip(.1)
    x,pool = (x-mu)/scale,(pool-mu)/scale
    preds = []
    for _ in range(models):
        idx = rng.integers(len(x),size=len(x))
        cols = rng.choice(x.shape[1],size=13,replace=False)
        train = x[idx][:,cols]
        center = y[idx].mean(0)
        beta = np.linalg.solve(train.T@train+3*np.eye(len(cols)),train.T@(y[idx]-center))
        preds.append((pool[:,cols]@beta+center).clip(1))
    return np.stack(preds)

def evaluate(g,target):
    net = map_net(g,target)
    reread = Net.parse(net.verilog())
    nodes = prove(reread)
    return *reread.metrics(),nodes

def run(config,target,seed,method,cache,rows):
    n = config['width']
    rng = random.Random(seed)
    model_rng = np.random.default_rng(seed)
    ref = config['references'][target]
    designs,features,points,seen = [],[],[],set()
    def observe(label,genome,g,pred=None):
        key = g.key()
        seen.add(key)
        if key not in cache:
            cache[key] = evaluate(g,target)
        area,depth,degree,bdd = cache[key]
        designs.append(genome)
        features.append(g.features())
        points.append((area,depth))
        rows.append(dict(target=target,seed=seed,method=method,step=len(points),label=label,
                         cells=area,levels=depth,fanout=degree,proof_nodes=bdd,
                         hv=hv(points,ref),estimate_cells='' if pred is None else float(pred[0]),
                         estimate_levels='' if pred is None else float(pred[1]),genome=genome.dump()))
    for label,genome in baselines(n).items():
        g = build(genome)
        if g.key() not in seen:
            observe(label,genome,g)
    if config['warm']<len(points) or config['budget']<config['warm']:
        raise ValueError('budget or warm start too small')
    while len(points)<config['budget']:
        warm = len(points)<config['warm']
        random_only = warm or method=='random'
        pool = []
        keys = set()
        frontier = front(points)
        need = 1 if random_only else config['pool']
        for _ in range(need*50):
            if random_only or rng.random()<.2:
                genome = sample(n,rng)
            else:
                parent = rng.choice(frontier) if rng.random()<.8 else rng.randrange(len(designs))
                genome = mutate(designs[parent],rng,rng.choice(designs))
            g = build(genome)
            key = g.key()
            if key not in keys and key not in seen:
                pool.append((genome,g))
                keys.add(key)
            if len(pool)==need:
                break
        if not pool:
            raise RuntimeError('proposal space exhausted')
        pred = None
        if random_only or method=='blind':
            pick = rng.randrange(len(pool))
        elif method=='learned':
            forecasts = predict(features,points,[g.features() for _,g in pool],model_rng)
            current = [points[i] for i in frontier]
            gain = [sum(hv(current+[tuple(x)],ref) for x in batch) for batch in forecasts.transpose(1,0,2)]
            pick = (rng.randrange(len(pool)) if rng.random()<.12 or max(gain)==min(gain)
                    else int(np.argmax(gain)))
            pred = forecasts[:,pick].mean(0)
        else:
            raise ValueError(method)
        observe('warm' if warm else 'proposal',*pool[pick],pred)
    return hv(points,ref)

def export(genome,target,path):
    g = build(genome)
    net = map_net(g,target)
    prove(Net.parse(net.verilog()))
    path.parent.mkdir(exist_ok=True,parents=True)
    path.with_suffix('.v').write_text(net.verilog())
    path.with_suffix('.json').write_text(genome.dump())
    return net.metrics()

def study(config,out):
    out.mkdir(parents=True,exist_ok=True)
    rows = []
    summary = {}
    for target,ref in config['references'].items():
        cache = {}
        results = {}
        for method in ['random','blind','learned']:
            results[method] = [run(config,target,s,method,cache,rows) for s in config['seeds']]
            print(target,method,results[method],flush=True)
        all_rows = [r for r in rows if r['target']==target]
        points = [(r['cells'],r['levels']) for r in all_rows]
        best = []
        for i in front(points):
            row = all_rows[i]
            path = out/target/('c%d_d%d'%points[i])
            export(Genome.load(row['genome']),target,path)
            best.append({k:row[k] for k in ('cells','levels','seed','method','step','label')})
        pairs = {}
        for method in ('random','blind'):
            delta = [x-y for x,y in zip(results['learned'],results[method])]
            pairs[method] = dict(delta=delta,median=statistics.median(delta),
                                 wins=sum(x>0 for x in delta),ties=delta.count(0))
        summary[target] = dict(hv=results,reference=ref,unique=len(cache),pooled_front=best,
                               paired_learned_minus=pairs,warm_hv=all_rows[config['warm']-1]['hv'])
        with (out/'observations.csv').open('w',newline='') as f:
            writer = csv.DictWriter(f,fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
        (out/'summary.json').write_text(json.dumps(summary,indent=2))
    (out/'config.json').write_text(json.dumps(config,indent=2))

if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--config',default='configs/study.json')
    p.add_argument('--out',default='results')
    p.add_argument('--export',help='path to a genome JSON file')
    p.add_argument('--target',default='lut4')
    args = p.parse_args()
    if args.export:
        print(export(Genome.load(Path(args.export).read_text()),args.target,Path(args.out)/'candidate'))
    else:
        study(json.loads(Path(args.config).read_text()),Path(args.out))
