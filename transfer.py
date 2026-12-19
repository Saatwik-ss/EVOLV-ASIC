"""Retarget pooled fronts without retraining. Includes all six control designs."""
import csv
from pathlib import Path
from architecture import Genome,build,baselines
from search import evaluate,front

def run(folder):
    rows = []
    choices = [('control',name,d) for name,d in baselines(16).items()]
    for origin in ('nand2','lut4'):
        for path in sorted((folder/origin).glob('*.json')):
            choices.append((origin,path.stem,Genome.load(path.read_text())))
    for origin,name,d in choices:
        graph = build(d)
        row = dict(origin=origin,design=name)
        for target in ('nand2','lut4'):
            count,depth,fanout,_ = evaluate(graph,target)
            row.update({target+'_cells':count,target+'_levels':depth,target+'_fanout':fanout})
        rows.append(row)
    for target in ('nand2','lut4'):
        points = [(r[target+'_cells'],r[target+'_levels']) for r in rows]
        efficient = {points[i] for i in front(points)}
        for r,pt in zip(rows,points):
            r[target+'_efficient'] = int(pt in efficient)
    with (folder/'transfer.csv').open('w',newline='') as f:
        writer = csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    for source,target in [('nand2','lut4'),('lut4','nand2')]:
        flags = [r[target+'_efficient'] for r in rows if r['origin']==source]
        print(source,'to',target,sum(flags),'of',len(flags))

if __name__=='__main__':
    run(Path('results'))
