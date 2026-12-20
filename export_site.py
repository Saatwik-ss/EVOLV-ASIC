"""Rebuild the Pages explorer from the archived studies. Run from the repo root."""
import csv
import json
import re
from pathlib import Path


def network(path, width, cells, levels):
    # Renumber topologically so that the browser can evaluate each node in order.
    mapping = {i: i for i in range(2 + 2 * width)}
    depth = [0] * len(mapping)
    gates, outputs = [], []
    for line in path.read_text().splitlines():
        gate = re.fullmatch(r"wire t(\d+) = \d+'h([0-9a-fA-F]+) >> \{(.+)\};", line)
        if gate:
            wire, truth, inputs = gate.groups()
            pins = [mapping[int(s)] for s in re.findall(r"t(\d+)", inputs)]
            mapping[int(wire)] = len(depth)
            depth.append(1 + max(depth[i] for i in pins))
            gates.append([int(truth, 16), *pins])
        output = re.fullmatch(r"assign y\[(\d+)\] = t(\d+);", line)
        if output:
            assert int(output[1]) == len(outputs)
            outputs.append(mapping[int(output[2])])
    assert len(outputs) == width + 1 and len(gates) == cells and max(depth) == levels
    return dict(gates=gates, outputs=outputs)


def export(folder, target, prefix):
    summary = json.loads((folder / 'summary.json').read_text())
    config = json.loads((folder / 'config.json').read_text())
    with (folder / 'observations.csv').open(newline='') as stream:
        points = sorted({(int(row['cells']), int(row['levels']))
                         for row in csv.DictReader(stream) if row['target'] == target})
    designs = []
    for row in summary[target]['pooled_front']:
        cells, levels = row['cells'], row['levels']
        verilog = folder / target / f'c{cells}_d{levels}.v'
        designs.append(network(verilog, config['width'], cells, levels))
    (Path('docs') / (prefix + 'summary.json')).write_bytes((folder / 'summary.json').read_bytes())
    return dict(width=config['width'], seeds=config['seeds'], points=points, designs=designs)


if __name__ == '__main__':
    root = Path('results')
    data = dict(lut4=export(root, 'lut4', ''), nand2=export(root, 'nand2', ''),
                scale=export(root / 'scale', 'lut4', 'scale-'))
    Path('docs/networks.json').write_text(json.dumps(data, separators=(',', ':')) + '\n')
