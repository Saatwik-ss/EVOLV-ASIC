# Algorithms and extension points

## Search space

A genome lists segments as exclusive end, carry mode and split rule. Endpoints strictly increase. The final end gives the width, an integer from 2 to 128. An optional triple (lo, hi, cut) fixes the split of a particular half-open interval. Each interval accepts at most one override. The genotype can split or merge segments, change their local strategy, recombine two parents at a bit boundary and edit internal prefix edges. The resulting graph is compacted by walking the output cones. Identical commutative nodes share storage. Dead interval choices do not receive another evaluation within the run when they produce an identical ordered DAG.

For bit i, generate is a AND b and propagate is a XOR b. For two adjacent intervals with lower summary (Gl, Pl) and higher summary (Gh, Ph), the parent summary is (Gh OR (Ph AND Gl), Ph AND Pl). Each split uses disjoint intervals with no skipped bit. The true input to a segment beginning at s is G[0,s) with input carry zero. The final output includes G[0,n).

To see why the grouping is valid, write each carry function as `f(c) = G | (P & c)`. Substituting the lower function into the higher one gives `Gh | (Ph & Gl) | (Ph & Pl & c)`. Function composition is associative, so any legal parenthesization preserves the carry. Interval order still matters. This is the [standard carry-lookahead recurrence](https://pages.hmc.edu/harris/class/hal/lect12.pdf#page=3).

- **chain** ripples the segment's actual incoming carry locally.
- **look** computes each local prefix and injects the actual segment input.
- **select** computes local sums under both possible incoming carries and selects by the true prefix carry. For the first segment the known input zero allows a simple chain.
- **left** peels one high bit, **right** peels one low bit, **balanced** halves the interval, **power** takes the largest strictly smaller power-of-two upper group and **aligned** clears the lowest set bit of the exclusive end. If that boundary lies at or below the start, it takes the largest strictly smaller power-of-two lower group. The high bit's segment determines the rule unless overridden.

The controls are ripple, dense power splits, aligned tree, balanced recursive splits, four-bit carry-select and four-bit sparse chain. They are defined by these exact rules. The tool makes no claim that they represent optimal implementations of named industrial adders.

## Generic mapping

**mapping.py** expands AND, OR and XOR into NAND2 networks with structural sharing. A tied-input NAND is an inverter. The LUT backend enumerates unions of child cuts with at most k leaves and ranks by minimum arrival depth, fractional area flow, leaf count and lexical order. Area flow divides upstream flow by the original fanout. It keeps eight cuts plus the trivial cut per node. Backward covering from all outputs produces only demanded LUTs. Truth tables are computed by evaluating each cut on packed assignments to its leaves. Targets lut3 through lut6 are supported. The mapper counts connected constant leaves as inputs if present and does not model dedicated carry chains.

A candidate's objectives are cell count and longest combinational path in unit cell levels. Fanout is the largest number of cell input pins driven by any one signal, including primary inputs and constants. Tied pins count separately and output assignments add no load. A design is nondominated when no other candidate is no worse in both objectives and better in one. Hypervolume is the union of rectangles from nondominated points to a fixed worse reference. References are (600,96) for 16-bit NAND2, (160,20) for 16-bit LUT4, and (450,40) for 32-bit LUT4. A point outside the rectangle contributes zero. Reference points and cut pruning are explicit sources of sensitivity.

## Acquisition

Every run starts with the controls followed by randomly generated graphs. The random policy samples the grammar using the fixed rules in `sample`. This produces a nonuniform distribution over DAGs. Mutation and learned search draw candidate pools from a mixture of fresh samples (20%) and mutated parents. Of mutated proposals, 80% draw a parent from the current frontier. A second parent can contribute high segments. Unguided mutation picks a random pool member. Learned selection uses a fresh 12-model bootstrap ensemble at each step.

Eighteen numeric features describe the unmapped DAG. These include operation counts, depth profile, aggregate span and fanout statistics. Each model draws rows with replacement and 13 columns without replacement. The ensemble shares feature scales estimated from all observations in the current run, with a floor of 0.1 on each standard deviation. Each model uses ridge regression with penalty 3 to predict both objectives.

With `ridge_intercept` set to `fit` (the default), let X and Y denote the bootstrap feature and objective matrices. Subtract their respective column means to obtain Xc and Yc. Solve `(Xcᵀ Xc + 3I) B = Xcᵀ Yc` and predict `mean(Y) + (x - mean(X)) B` for each similarly scaled proposal x. This leaves the [intercept unpenalized](https://online.stat.psu.edu/stat508/Lesson06.html). Resampling changes the feature mean even when the full training set was centered.

The archived `fixed` option centers Y but uses the full training mean for X and the proposals. That constrains the prediction at the full training mean to the bootstrap target mean. It generally gives different coefficients and proposal rankings. Both options clip each prediction to a minimum of one.

The mean hypervolume of the current frontier plus each forecast ranks proposals. Subtracting the current constant volume leaves the same ranking. With probability 0.12, or with a flat acquisition, select randomly. This heuristic reflects ensemble disagreement without assuming calibrated posterior probabilities. Predictions never enter the measured frontier. Caches store deterministic evaluation results only and do not share labels with another search's learner.

## Verification boundary

The exporter emits one-bit wires assigned from a right-shifted constant table. A parser reads the exact emitted subset, checks order and widths, and requires a byte-equivalent serialization after newline normalization. **prove.py** interprets these cells as reduced ordered binary decision diagrams with interleaved low-to-high variables a0,b0,a1,b1 and so on. A separate bitwise specification uses parity and majority truth tables. Canonical identity of every sum bit and carry for the shared variable order proves equality in the two-state Boolean model. The corrupted-table test ensures the checker can reject incorrect circuits. The proof assumes the parser semantics, input pin mapping and BDD implementation. This is not a timing, X-propagation or physical fault proof.

To extend the system, add a legal operator in **architecture.py**, implement its mapping in **mapping.py**, and provide independent semantics in **prove.py**. For new physical targets replace evaluate with an equivalence-gated synthesis callback and choose references in physical units before running experiments. Retain the control set, budget and evidence separately for each target.
