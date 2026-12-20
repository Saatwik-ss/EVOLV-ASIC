import csv
import json
import random
import statistics
import unittest
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import search
import transfer
import verify
from architecture import Genome, baselines, build, mutate, sample
from mapping import Net, lut, map_net
from prove import prove


class Verification(unittest.TestCase):
    def test_exhaustive(self):
        rng = random.Random(392)
        for genome in list(baselines(5).values()) + [sample(5, rng) for _ in range(4)]:
            g = build(genome)
            for target in ("nand2", "lut3", "lut4", "lut5", "lut6"):
                net = Net.parse(map_net(g, target).verilog())
                prove(net)
                for a, b in product(range(32), repeat=2):
                    self.assertEqual(net.simulate(a, b), a + b)

    def test_malformed(self):
        for genome in (
            Genome(((2, "chain", "power"),), ((0, 2, 2),)),
            Genome(((3, "bad", "left"),)),
            Genome(((4, "look", "power"), (2, "chain", "left"))),
        ):
            with self.assertRaises(ValueError):
                build(genome)

    def test_fault(self):
        net = lut(build(baselines(16)["select4"]))
        idx = net.outputs[0]
        inputs, table = net.cells[idx]
        net.cells[idx] = inputs, table ^ 1
        with self.assertRaises(ValueError):
            prove(net)

    def test_verilog_validation(self):
        source = Net(2, {6: ((2, 3), 7)}, [6, 2, 3]).verilog()
        self.assertEqual(Net.parse(source.replace("\n", "\r\n")).verilog(), source)
        for corrupt in (
            "",
            source.replace("a[0]", "a[1]"),
            source.replace("4'h7", "3'h7"),
            source.replace("4'h7", "4'h10"),
            source.replace("t3,t2", "t6,t2"),
            source.replace("wire t6", "wire t5"),
            source.replace("= t6;", "= t77;"),
            source.replace("y[1]", "y[2]"),
            source.replace("endmodule", ""),
        ):
            with self.subTest(source=corrupt), self.assertRaises(ValueError):
                Net.parse(corrupt)

    def test_genome_schema(self):
        base = {"segments": [[4, "chain", "left"]]}
        self.assertEqual(Genome.load(json.dumps(base)), baselines(4)["ripple"])
        for item in (
            None,
            {},
            {"segments": None},
            {"segments": [[2.5, "chain", "left"]]},
            dict(base, edits=[[0, 4, 1], [0, 4, 2]]),
            dict(base, edits=[[False, 4, 2]]),
        ):
            with self.subTest(item=item), self.assertRaises(ValueError):
                Genome.load(json.dumps(item))
        with self.assertRaises(ValueError):
            mutate(baselines(4)["ripple"], random.Random(0), baselines(5)["ripple"])

    def test_fanout_counts_tied_pins_and_primary_inputs(self):
        net = Net(2, {6: ((2, 2), 7), 7: ((2, 6), 7)}, [6, 7, 2])
        self.assertEqual(net.metrics(), (2, 2, 3))

    def test_mutation(self):
        rng = random.Random(17)
        parent = sample(13, rng)
        for _ in range(32):
            parent = mutate(parent, rng, sample(13, rng))
            self.assertEqual(Genome.load(parent.dump()), parent)
            prove(lut(build(parent)))

    def test_volume(self):
        points = [(2, 5), (5, 2), (6, 5), (2, 5)]
        self.assertEqual(search.hv(points, (10, 10)), 55)
        self.assertEqual(search.hv(points, (4, 4)), 0)

    def test_volume_against_grid(self):
        rng = random.Random(9)
        for size in range(20):
            points = [(rng.randrange(12), rng.randrange(12)) for _ in range(size)]
            area = sum(
                any(x <= i and y <= j for x, y in points) for i, j in product(range(8), range(9))
            )
            self.assertEqual(search.hv(points, (8, 9)), area)

    def test_bootstrap_ridge_with_free_intercept(self):
        # Solve an augmented least-squares system with no penalty on the constant.
        x = np.array([[1.0, 2.0], [2.0, 3.0], [5.0, 4.0], [8.0, 3.0]])
        y = np.array([[11.0, 9.0], [14.0, 6.0], [24.0, 5.0], [25.0, 4.0]])
        z = (x - x.mean(0)) / x.std(0)
        actual = search.predict(x, y, x, np.random.default_rng(12), models=4)
        rng = np.random.default_rng(12)
        for predictions in actual:
            rows = rng.integers(len(x), size=len(x))
            cols = rng.choice(2, size=2, replace=False)
            design = np.column_stack([np.ones(len(x)), z[:, cols]])
            augmented = np.vstack([design[rows], np.diag([0, np.sqrt(3), np.sqrt(3)])])
            response = np.vstack([y[rows], np.zeros((3, 2))])
            coef = np.linalg.lstsq(augmented, response, rcond=None)[0]
            np.testing.assert_allclose(predictions, (design @ coef).clip(1))

    def test_invalid_run_does_not_consume_budget(self):
        config = {"width": 8, "budget": 8, "warm": 6, "pool": 2, "references": {"lut4": [100, 20]}}
        for change in (
            {"width": 129},
            {"warm": 1},
            {"pool": 0},
            {"budget": 4},
            {"references": {"lut4": [float("nan"), 10]}},
            {"ridge_intercept": "bad"},
        ):
            rows = []
            with self.subTest(change=change), self.assertRaises(ValueError):
                search.run(config | change, "lut4", 1, "learned", {}, rows)
            self.assertFalse(rows)

    def test_study_replay_and_transfer(self):
        config = {
            "seeds": [5, 17],
            "width": 8,
            "budget": 9,
            "warm": 8,
            "pool": 3,
            "references": {"lut4": [100, 20], "nand2": [300, 60]},
        }
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            folder = Path(directory)
            search.study(config, folder)
            verify.replay(folder)
            summary = json.loads((folder / "summary.json").read_text())
            (folder / "lut4" / "obsolete.json").write_text("invalid")
            choices = list(transfer.frontier_genomes(folder))
            self.assertEqual(
                len(choices), 6 + sum(len(s["pooled_front"]) for s in summary.values())
            )
            self.assertTrue(all(genome.width == 8 for _, _, genome in choices))
            path = folder / "observations.csv"
            with path.open() as f:
                rows = list(csv.DictReader(f))
            for target, result in summary.items():
                scores = [
                    float(r["hv"])
                    for r in rows
                    if r["target"] == target
                    and r["method"] == "random"
                    and int(r["step"]) == config["warm"]
                ]
                self.assertEqual(result["warm_hv_by_seed"], scores)
                self.assertEqual(result["warm_hv"], statistics.median(scores))
            summary_path = folder / "summary.json"
            original = summary_path.read_text()
            summary["nand2"]["warm_hv"] += 1
            summary_path.write_text(json.dumps(summary))
            with self.assertRaisesRegex(ValueError, "warm-start scores"):
                verify.replay(folder)
            summary_path.write_text(original)
            rows[0]["hv"] = "0"
            with path.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=rows[0])
                writer.writeheader()
                writer.writerows(rows)
            with self.assertRaisesRegex(ValueError, "hypervolume"):
                verify.replay(folder)

    def test_target_specific_cache(self):
        config = {
            "width": 8,
            "budget": 6,
            "warm": 6,
            "pool": 1,
            "references": {"lut4": [100, 20], "nand2": [300, 60]},
        }
        cache = {}
        for target in config["references"]:
            rows = []
            search.run(config, target, 1, "random", cache, rows)
            self.assertEqual(
                rows[0]["cells"], map_net(build(baselines(8)["ripple"]), target).metrics()[0]
            )

    def test_deterministic(self):
        c = {
            "seeds": [33],
            "references": {"lut4": [130, 18]},
            "width": 8,
            "budget": 12,
            "warm": 8,
            "pool": 5,
        }
        runs = [[], []]
        for rows in runs:
            search.run(c, "lut4", 33, "learned", {}, rows)
        self.assertEqual(runs[0], runs[1])

    def test_saved(self):
        for path in Path("results").rglob("*.v"):
            net = Net.parse(path.read_text())
            prove(net)
            genome = Genome.load(path.with_suffix(".json").read_text())
            self.assertEqual(map_net(build(genome), path.parent.name).verilog(), net.verilog())
        for path in Path("results").rglob("observations.csv"):
            with path.open() as f:
                rows = list(csv.DictReader(f))
            config = (
                json.loads((path.parent / "config.json").read_text())
                if (path.parent / "config.json").exists()
                else None
            )
            if not config:
                continue
            for seed, target in product(config["seeds"], config["references"]):
                groups = [
                    [
                        r
                        for r in rows
                        if r["seed"] == str(seed) and r["target"] == target and r["method"] == m
                    ]
                    for m in ["random", "blind", "learned"]
                ]
                for group in groups:
                    self.assertEqual(len(group), config["budget"])
                    self.assertEqual(len({r["genome"] for r in group}), len(group))
                    scores = [float(r["hv"]) for r in group]
                    self.assertEqual(sorted(scores), scores)
                    self.assertEqual(
                        [r["genome"] for r in group[: config["warm"]]],
                        [r["genome"] for r in groups[0][: config["warm"]]],
                    )
