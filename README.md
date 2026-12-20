# EVOLV-ASIC

[Interactive results showcase](https://saatwik-ss.github.io/EVOLV-ASIC/)

**Can a learned proposal rule find better carry networks under a fixed mapping budget, and do those choices survive a change of target?**

This repository searches a family of exact unsigned adders. It changes circuit topology, local speculative duplication, sharing and carry distribution. It generates Boolean networks and synthesizable Verilog, maps them to homogeneous NAND2 or LUT fabrics, proves their outputs and feeds the measured graph properties back into search. Only these generic mappings are evaluated. No process library, FPGA place-and-route or measured power is implied.

![Budget curve and mapped frontier](results/figure.svg)

## Quick start

From this directory use Python 3.11 and NumPy. Proof, mapping and graph construction need only the standard library. The search and command-line replay also import NumPy. Verification checks remain active under `python -O`.

```sh
python -m pip install -r requirements.txt
python -m unittest -v
python verify.py
python search.py --export results/lut4/c66_d4.json --target nand2 --out example
```

The export writes **example/candidate.v** and its genome. The module name is **candidate**, with unsigned inputs a and b and full-precision y. Each one-bit internal wire indexes a constant truth table. Synthesis tools may optimize the structure further. Keep one candidate per compilation unit, or rename modules for comparisons.

## Run the studies

New studies fit an unpenalized intercept separately for each bootstrap sample. The checked-in observations and figure in **results/** use the original fixed intercept. The search CLI now defaults to **example/** to keep those files intact. Set `OPENBLAS_NUM_THREADS=1` to reproduce the numerical environment. Small differences in linear algebra can alter acquisition ties.

```sh
python search.py --config configs/study.json --out example/fitted
python search.py --config configs/scale.json --out example/fitted/scale
python transfer.py --folder example/fitted
python verify.py --folder example/fitted
```

To reproduce the archive, use the same commands with **results/config.json** and **results/scale/config.json** as inputs and **example/reproduced** as the output root. Transfer uses the frontiers listed in the study summary and ignores leftover files. With matplotlib 3.10.1 installed, run `python plot.py --folder example/fitted` after transfer. Transfer and plotting require both NAND2 and LUT4 in the selected study.

With `yosys` or `yowasp-yosys` on PATH, run `python verify.py --sat results/lut4/c66_d4.v` for a SAT proof against widened addition. All 28 archived exports and all 28 fitted-run exports passed this independent check with YoWASP Yosys 0.72.

## Results with fitted intercepts

The same budgets, seeds and controls yielded the following median hypervolumes. Wins compare the fitted policy with unguided mutation on matching seeds. The small sample, especially at 32 bits, limits generalization. Hypervolume measures a set of cost and depth tradeoffs, so an increase can coexist with a worse circuit at a particular depth.

| Target | Archived learned median | Fitted learned median | Fitted wins vs mutation |
|---|---:|---:|---:|
| 16-bit NAND2 | 27,264.5 | 27,453.5 | 8/8 |
| 16-bit LUT4 | 1,688.5 | 1,698 | 8/8 |
| 32-bit LUT4 | 11,435 | 11,467 | 2/3 |

## Archived results

Three policies saw the same six named controls and identical seed-specific initial samples. Each received 48 evaluations for 16-bit designs including 12 warm starts, and 28 for the 32-bit study including 10 warm starts. Search budgets count unique input DAGs within a run. Equal budgets need not entail equal CPU time. Larger dominated hypervolume is better at the fixed reference point for each row. Scores across rows use different scales.

| Target | Seeds | Random median | Unguided mutation median | Learned median | Learned wins vs mutation |
|---|---:|---:|---:|---:|---:|
| 16-bit NAND2 | 8 | 25,714.5 | 26,074.5 | 27,264.5 | 8/8 |
| 16-bit LUT4 | 8 | 1,652 | 1,657 | 1,688.5 | 8/8 |
| 32-bit LUT4 | 3 | 11,365 | 11,401 | 11,435 | 2/3 |

The 32-bit mutation and learned medians above should be read alongside the raw paired results in **results/scale/summary.json**. The samples are exploratory. The fixed-budget outcomes do not establish asymptotic superiority or timing gains.

- At four LUT levels a learned 16-bit graph used **66 LUT4 cells** versus **80** for the four-bit carry-select control. Both use four four-bit segments. Only the last three speculate because the first has a known zero carry. Changing the split rule for the third segment altered sharing across prefix outputs. The exact genome is in **results/lut4/c66_d4.json**.
- At twenty NAND2 levels a learned design used **417 cells** versus **452** for the dense power split. Its maximum internal fanout was 10 versus 5. Logical depth cannot settle whether this wins after buffering or routing.
- The target-transfer study remapped the pooled frontiers and controls. Two of 16 NAND2-selected networks were nondominated on LUT4 within that combined set. Zero of five LUT4-selected networks were nondominated on NAND2. One borrowed design mapped to **56 LUTs at five levels**, improving upon the original LUT-only search's 59 at the same depth. This is post-search evidence for testing multiple mappings, excluded from budgeted scores.
- **2,556 evaluation records** were replayed across the studies, covering 1,993 distinct genome/target pairs. Some different genomes collapse to identical graphs. Search cached 861 and 851 distinct graphs in the two 16-bit targets and 175 in the scaling study. The 28 saved frontier circuits include at most one representative per objective pair in each study.

## Method and evidence

[Algorithm details](docs/method.md) describe the grammar, learning rule, mapper and proof. **observations.csv** includes genomes, acquisition predictions, realized counts, depth, internal pin fanout, BDD node counts and cumulative hypervolume. **summary.json** stores final volumes, paired differences, references and pooled frontiers. **transfer.csv** holds the separate cross-mapping experiment. The plots show the median and full seed range, with the vertical axis zoomed to the post-control search.

Tests enumerate all 1,024 five-bit input pairs on 50 circuit/target combinations. They also cover odd widths, corrupted logic and Verilog, malformed genomes, hypervolume integration, ridge fitting, cache isolation, repeatability and saved results. Replay checks recorded metrics and, for configured studies, graph uniqueness, budgets and cumulative scores. It cross-checks warm-start and final scores when a summary is present. The summary stores one warm-start score per seed in configuration order and their median in `warm_hv`.

## Research context and next experiments

[PrefixRL](https://arxiv.org/abs/2205.07000) demonstrates learned graph search and the danger of relying on analytical proxies. [BOOM-Explorer](https://ieee-ceda.org/media/boom-explorer-risc-v-boom-microarchitecture-design-space-exploration-framework) motivates small-budget multiobjective sampling. [AXON](https://arxiv.org/abs/2603.28184) connects topology and cell mapping. EVOLV-ASIC tests a smaller question using a legal-by-construction hybrid grammar, explicit bootstrap predictions and a target-transfer check. The family is currently restricted to exact two-operand combinational addition.

Next, use a real Liberty library and independently timed synthesis, add fanout and buffer costs, evaluate routed interconnect, and reserve more widths and seeds before tuning proposal policies. Test carry-chain primitives on a selected FPGA. Neither cell count nor logic levels measure area in square microns, delay in nanoseconds, or energy.
