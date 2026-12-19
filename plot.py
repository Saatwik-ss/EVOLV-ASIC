"""Regenerate the report figure from measured data. Optional matplotlib dependency."""
import csv
import json
from pathlib import Path
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
mpl.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False,
                     'axes.spines.left':False,'axes.spines.bottom':False,
                     'text.color':'#132e47','axes.labelcolor':'#132e47',
                     'axes.titleweight':'bold','svg.hashsalt':'portfolio','svg.fonttype':'none'})
navy,teal,orange = '#264565','#008476','#d66432'
fig, (a,b) = plt.subplots(1,2,figsize=(12.5,4.3),layout='constrained')
for ax in (a,b):
    ax.grid(axis='y',color='#e4ebee')
    ax.set_axisbelow(True)
    ax.tick_params(length=0,pad=6)

from statistics import median
with open('results/observations.csv') as f:
    data = [r for r in csv.DictReader(f) if r['target']=='lut4']
for name,color in [('random',orange),('blind',navy),('learned',teal)]:
    part = [r for r in data if r['method']==name]
    series = [[float(r['hv']) for r in part if int(r['step'])==i] for i in range(1,49)]
    a.plot(range(1,49),list(map(median,series)),color=color,label=name,lw=2)
    a.fill_between(range(1,49),list(map(min,series)),list(map(max,series)),color=color,alpha=.09)
a.set(title='16-bit LUT4 search, median and range',xlabel='Evaluation budget',ylabel='Dominated hypervolume',xlim=(6,48),ylim=(1640,1715))
a.legend(frameon=False)
seen = {(int(r['cells']),int(r['levels'])) for r in data}
b.scatter(*zip(*seen),s=13,color='#bfcdd6',alpha=.5,label='Evaluated')
with open('results/transfer.csv') as f:
    rows = list(csv.DictReader(f))
for name,label,color,marker in [('control','Controls',orange,'x'),('lut4','LUT4 frontier',teal,'o'),('nand2','From NAND2 frontier',navy,'+')]:
    xy = [(int(r['lut4_cells']),int(r['lut4_levels'])) for r in rows if r['origin']==name]
    b.scatter(*zip(*xy),s=54,marker=marker,color=color,label=label)
b.set(title='Mapped circuits, lower is better',xlabel='LUT4 cells',ylabel='Logic levels')
b.legend(frameon=False,loc='upper right',fontsize=9)

fig.savefig("results/figure.svg",metadata={'Date':None})

# Normalize path whitespace for clean text diffs across plotting backends.
svg = Path("results/figure.svg")
svg.write_text("\n".join(line.rstrip() for line in svg.read_text().splitlines())+"\n")
