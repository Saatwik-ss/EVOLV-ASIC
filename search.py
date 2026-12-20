"""Budgeted exploration over circuit DAGs with exact two-objective hypervolume."""

import argparse
import csv
import json
import random
import statistics
from pathlib import Path

import numpy as np

from architecture import Genome, baselines, build, check_width, mutate, sample
from mapping import TARGETS, Net, map_net
from prove import prove

METHODS = ("random", "blind", "learned")


def front(points):
    """Return one index per nondominated pair, minimizing both objectives."""
    best = float("inf")
    answer = []
    for i in sorted(range(len(points)), key=lambda i: tuple(points[i])):
        if points[i][1] < best:
            answer.append(i)
            best = points[i][1]
    return answer


def hv(points, ref):
    """Integrate horizontal strips of the frontier inside the reference point."""
    height = ref[1]
    total = 0.0
    for i in front(points):
        x, y = points[i]
        if x < ref[0] and y < height:
            total += (ref[0] - x) * (height - y)
            height = y
    return total


def predict(x, y, pool, rng, models=12, *, ridge_intercept="fit"):
    """Bootstrap ridge models with shared scaling and sample-specific intercepts."""
    if ridge_intercept not in ("fit", "fixed"):
        raise ValueError("ridge_intercept must be fit or fixed")
    x, y, pool = (np.asarray(v, dtype=float) for v in (x, y, pool))
    mu, scale = x.mean(0), x.std(0).clip(0.1)
    x, pool = (x - mu) / scale, (pool - mu) / scale
    preds = []
    for _ in range(models):
        idx = rng.integers(len(x), size=len(x))
        cols = rng.choice(x.shape[1], size=min(13, x.shape[1]), replace=False)
        train = x[idx][:, cols]
        query = pool[:, cols]
        # Resampling moves the feature mean away from the full-data origin.
        # The archived studies fixed the prediction there at the bootstrap mean.
        if ridge_intercept == "fit":
            origin = train.mean(0)
            train = train - origin
            query = query - origin
        center = y[idx].mean(0)
        beta = np.linalg.solve(train.T @ train + 3 * np.eye(len(cols)), train.T @ (y[idx] - center))
        preds.append((query @ beta + center).clip(1))
    return np.stack(preds)


def verified_net(graph, target):
    net = Net.parse(map_net(graph, target).verilog())
    return net, prove(net)


def evaluate(g, target):
    net, nodes = verified_net(g, target)
    return *net.metrics(), nodes


def propose(n, need, designs, frontier, seen, rng, random_only):
    """Draw distinct unevaluated graphs with a bounded number of attempts."""
    pool = []
    keys = set()
    for _ in range(need * 50):
        if random_only or rng.random() < 0.2:
            genome = sample(n, rng)
        else:
            parent = rng.choice(frontier) if rng.random() < 0.8 else rng.randrange(len(designs))
            genome = mutate(designs[parent], rng, rng.choice(designs))
        graph = build(genome)
        key = graph.key()
        if key not in keys and key not in seen:
            pool.append((genome, graph))
            keys.add(key)
        if len(pool) == need:
            break
    if not pool:
        raise RuntimeError(f"no new graph after {need * 50} attempts at width {n}")
    return pool


def select_learned(forecasts, current, ref, rng):
    """Rank by mean predicted hypervolume, with random exploration."""
    scores = [
        sum(hv(current + [tuple(point)], ref) for point in batch)
        for batch in forecasts.transpose(1, 0, 2)
    ]
    if rng.random() < 0.12 or max(scores) == min(scores):
        return rng.randrange(len(scores))
    return int(np.argmax(scores))


def validate_run(config, target, method):
    check_width(config["width"])
    if target not in TARGETS or method not in METHODS:
        raise ValueError(f"unsupported target or method: {target}, {method}")
    for name in ("budget", "warm", "pool"):
        if type(config[name]) is not int or config[name] < 1:
            raise ValueError(f"{name} must be a positive integer")
    if config["budget"] < config["warm"]:
        raise ValueError("budget must cover the warm start")
    ref = config["references"][target]
    if (
        not isinstance(ref, (list, tuple))
        or len(ref) != 2
        or not all(type(v) in (int, float) and np.isfinite(v) and v > 0 for v in ref)
    ):
        raise ValueError("expected two positive finite reference coordinates")
    if config.get("ridge_intercept", "fit") not in ("fit", "fixed"):
        raise ValueError("ridge_intercept must be fit or fixed")


def run(config, target, seed, method, cache, rows):
    validate_run(config, target, method)
    n = config["width"]
    rng = random.Random(seed)
    model_rng = np.random.default_rng(seed)
    ref = config["references"][target]
    designs, features, points, seen = [], [], [], set()

    def observe(label, genome, g, pred=None):
        key = g.key()
        seen.add(key)
        cache_key = (target, key)
        if cache_key not in cache:
            cache[cache_key] = evaluate(g, target)
        area, depth, degree, bdd = cache[cache_key]
        designs.append(genome)
        features.append(g.features())
        points.append((area, depth))
        rows.append(
            {
                "target": target,
                "seed": seed,
                "method": method,
                "step": len(points),
                "label": label,
                "cells": area,
                "levels": depth,
                "fanout": degree,
                "proof_nodes": bdd,
                "hv": hv(points, ref),
                "estimate_cells": "" if pred is None else float(pred[0]),
                "estimate_levels": "" if pred is None else float(pred[1]),
                "genome": genome.dump(),
            }
        )

    controls = {}
    for label, genome in baselines(n).items():
        g = build(genome)
        controls.setdefault(g.key(), (label, genome, g))
    if config["warm"] < len(controls):
        raise ValueError(f"warm start must cover {len(controls)} distinct controls")
    for control in controls.values():
        observe(*control)
    while len(points) < config["budget"]:
        warm = len(points) < config["warm"]
        random_only = warm or method == "random"
        frontier = front(points)
        need = 1 if random_only else config["pool"]
        pool = propose(n, need, designs, frontier, seen, rng, random_only)
        pred = None
        if random_only or method == "blind":
            pick = rng.randrange(len(pool))
        else:
            forecasts = predict(
                features,
                points,
                [g.features() for _, g in pool],
                model_rng,
                ridge_intercept=config.get("ridge_intercept", "fit"),
            )
            current = [points[i] for i in frontier]
            pick = select_learned(forecasts, current, ref, rng)
            pred = forecasts[:, pick].mean(0)
        observe("warm" if warm else "proposal", *pool[pick], pred)
    return hv(points, ref)


def export(genome, target, path):
    net, _ = verified_net(build(genome), target)
    path.parent.mkdir(exist_ok=True, parents=True)
    path.with_suffix(".v").write_text(net.verilog())
    path.with_suffix(".json").write_text(genome.dump())
    return net.metrics()


def study(config, out):
    config = config.copy()
    config.setdefault("ridge_intercept", "fit")
    seeds = config["seeds"]
    if (
        not seeds
        or any(type(s) is not int or s < 0 for s in seeds)
        or len(set(seeds)) != len(seeds)
    ):
        raise ValueError("expected distinct nonnegative integer seeds")
    if not config["references"]:
        raise ValueError("at least one target is required")
    for target in config["references"]:
        validate_run(config, target, "learned")
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    summary = {}
    for target, ref in config["references"].items():
        cache = {}
        results = {}
        for method in METHODS:
            results[method] = [run(config, target, s, method, cache, rows) for s in config["seeds"]]
            print(target, method, results[method], flush=True)
        all_rows = [r for r in rows if r["target"] == target]
        points = [(r["cells"], r["levels"]) for r in all_rows]
        best = []
        for i in front(points):
            row = all_rows[i]
            cells, levels = points[i]
            path = out / target / f"c{cells}_d{levels}"
            export(Genome.load(row["genome"]), target, path)
            best.append({k: row[k] for k in ("cells", "levels", "seed", "method", "step", "label")})
        pairs = {}
        for method in ("random", "blind"):
            delta = [x - y for x, y in zip(results["learned"], results[method])]
            pairs[method] = {
                "delta": delta,
                "median": statistics.median(delta),
                "wins": sum(x > 0 for x in delta),
                "ties": delta.count(0),
            }
        warm_scores = [
            r["hv"] for r in all_rows if r["method"] == "random" and r["step"] == config["warm"]
        ]
        summary[target] = {
            "hv": results,
            "reference": ref,
            "unique": len(cache),
            "pooled_front": best,
            "paired_learned_minus": pairs,
            "warm_hv": statistics.median(warm_scores),
            "warm_hv_by_seed": warm_scores,
        }
    with (out / "observations.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    (out / "config.json").write_text(json.dumps(config, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--config", default="configs/study.json")
    p.add_argument("--out", type=Path, default=Path("example"))
    p.add_argument("--export", help="path to a genome JSON file")
    p.add_argument("--target", default="lut4")
    args = p.parse_args()
    if args.export:
        print(
            export(Genome.load(Path(args.export).read_text()), args.target, args.out / "candidate")
        )
    else:
        study(json.loads(Path(args.config).read_text()), args.out)
