"""Re-evaluate all saved observations or prove a circuit with an external SAT engine."""

import argparse
import csv
import json
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import median

from architecture import Genome, build
from mapping import Net
from prove import prove
from search import METHODS, evaluate, hv


def check_runs(path, config, runs):
    """Cross-check the run matrix and the seed order used for paired scores."""
    seeds = config["seeds"]
    expected = {(t, s, m) for t in config["references"] for s in seeds for m in METHODS}
    if runs.keys() != expected or any(len(points) != config["budget"] for points in runs.values()):
        raise ValueError(f"{path}: incomplete or unexpected study runs")

    summary_path = path.with_name("summary.json")
    if not summary_path.exists():
        return
    summary = json.loads(summary_path.read_text())
    for target, ref in config["references"].items():
        result = summary[target]
        if result["reference"] != ref:
            raise ValueError(f"{summary_path}: wrong reference for {target}")
        starts = [runs[target, seed, "random"][: config["warm"]] for seed in seeds]
        warm = [hv(points, ref) for points in starts]
        if result.get("warm_hv_by_seed") != warm or result["warm_hv"] != median(warm):
            raise ValueError(f"{summary_path}: incorrect warm-start scores for {target}")
        for method in METHODS:
            trials = [runs[target, seed, method] for seed in seeds]
            if [points[: config["warm"]] for points in trials] != starts:
                raise ValueError(f"{path}: unmatched warm starts for {target}/{method}")
            if result["hv"][method] != [hv(points, ref) for points in trials]:
                raise ValueError(f"{summary_path}: incorrect final scores for {target}/{method}")


def replay(folder):
    cache = {}
    count = 0
    for path in sorted(folder.rglob("observations.csv")):
        config_path = path.with_name("config.json")
        config = json.loads(config_path.read_text()) if config_path.exists() else None
        runs = defaultdict(list)
        seen = defaultdict(set)
        with path.open(newline="") as f:
            for number, row in enumerate(csv.DictReader(f), 2):
                location = f"{path}:{number}"
                key = row["genome"], row["target"]
                if key not in cache:
                    graph = build(Genome.load(key[0]))
                    cache[key] = graph.n, graph.key(), evaluate(graph, key[1])
                width, dag, metrics = cache[key]
                if metrics != tuple(
                    int(row[k]) for k in ("cells", "levels", "fanout", "proof_nodes")
                ):
                    raise ValueError(f"{location}: recorded metrics differ from {metrics}")
                if config is not None:
                    target = row["target"]
                    if width != config["width"] or target not in config["references"]:
                        raise ValueError(f"{location}: wrong width or target")
                    run = target, int(row["seed"]), row["method"]
                    points = runs[run]
                    if dag in seen[run] or int(row["step"]) != len(points) + 1:
                        raise ValueError(f"{location}: repeated graph or out-of-order step")
                    seen[run].add(dag)
                    points.append(metrics[:2])
                    score = hv(points, config["references"][target])
                    if float(row["hv"]) != score:
                        raise ValueError(f"{location}: expected hypervolume {score}")
                count += 1
        if config is not None:
            check_runs(path, config, runs)
    if not count:
        raise ValueError(f"no observations found in {folder}")
    print(count, "verified records,", len(cache), "distinct genome/target pairs")


def sat(path):
    net = Net.parse(path.read_text())
    prove(net)
    n = net.n
    wrapper = f"""
module miter(input [{n - 1}:0] a,b, output bad);
wire [{n}:0] y;
candidate c(a,b,y);
assign bad = y != ({{1'b0,a}} + {{1'b0,b}});
endmodule
"""
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "miter.v").write_text(net.verilog() + wrapper)
        yosys = shutil.which("yosys") or shutil.which("yowasp-yosys")
        if not yosys:
            raise FileNotFoundError("SAT verification requires yosys or yowasp-yosys on PATH")
        subprocess.run(
            [
                yosys,
                "-p",
                "read_verilog miter.v; prep -top miter -flatten; sat -verify -prove bad 0",
            ],
            check=True,
            cwd=d,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--sat", type=Path)
    p.add_argument("--folder", type=Path, default=Path("results"))
    args = p.parse_args()
    sat(args.sat) if args.sat else replay(args.folder)
