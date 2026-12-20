"""Retarget pooled fronts without retraining. Includes all six control designs."""

import argparse
import csv
import json
from pathlib import Path

from architecture import Genome, baselines, build
from search import evaluate, front

TARGETS = ("nand2", "lut4")


def frontier_genomes(folder):
    """Use the study's manifest so obsolete exports cannot enter the comparison."""
    width = json.loads((folder / "config.json").read_text())["width"]
    summary = json.loads((folder / "summary.json").read_text())
    if not all(target in summary for target in TARGETS):
        raise ValueError("transfer requires both NAND2 and LUT4 frontiers")
    for name, genome in baselines(width).items():
        yield "control", name, genome
    for origin in TARGETS:
        for row in summary[origin]["pooled_front"]:
            name = f"c{row['cells']}_d{row['levels']}"
            path = folder / origin / (name + ".json")
            genome = Genome.load(path.read_text())
            if genome.width != width:
                raise ValueError(f"wrong genome width in {path}")
            yield origin, name, genome


def run(folder):
    rows = []
    for origin, name, d in frontier_genomes(folder):
        graph = build(d)
        row = {"origin": origin, "design": name}
        for target in TARGETS:
            count, depth, fanout, _ = evaluate(graph, target)
            if origin == target and name != f"c{count}_d{depth}":
                raise ValueError(f"{origin}/{name} does not match its recorded objectives")
            row.update(
                {target + "_cells": count, target + "_levels": depth, target + "_fanout": fanout}
            )
        rows.append(row)
    for target in TARGETS:
        points = [(r[target + "_cells"], r[target + "_levels"]) for r in rows]
        efficient = {points[i] for i in front(points)}
        for r, pt in zip(rows, points):
            r[target + "_efficient"] = int(pt in efficient)
    with (folder / "transfer.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    for source, target in [("nand2", "lut4"), ("lut4", "nand2")]:
        flags = [r[target + "_efficient"] for r in rows if r["origin"] == source]
        print(source, "to", target, sum(flags), "of", len(flags))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path("results"))
    run(parser.parse_args().folder)
