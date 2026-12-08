# Failure-aware maximal k-plex enumeration: the original idea

**Idea.** When a branch of the search reaches a dead leaf F (no candidates left, but some excluded vertex w
still fits), store (F, w). By heredity every subset of F also lets w in, so any later node with
S ∪ C ⊆ F and w ∈ X can be skipped.

**Known result (sequential search).** Every dead leaf is explained by a maximal k-plex that was already
output, so output-aware pruning cuts everything the failure rule cuts. See `examples/failure_vs_output_trace.py`.

**Question tested here (parallel search).** With one thread per seed task, the output that explains a
failure may not exist yet when another thread could use the failure. Do shared failures prune work that
shared outputs cannot?

## Layout

| Path | What |
| --- | --- |
| `kplex/simulate.py` | Deterministic simulator: one search node per thread per tick, results visible to other threads after `delay` ticks, 7 sharing policies |
| `kplex/reference_enum.py` | Verified sequential enumerator (checked against brute force) used as ground truth |
| `scripts/test_correct.py` | Checks: policy `none` matches the reference exactly (outputs and node count); all policies give identical outputs; at 1 thread failures never prune once outputs are shared |
| `scripts/run_all.py` | Runs graphs x settings x thread counts x policies in a process pool; resumable CSV output |
| `scripts/analyze.py` | Totals per setting and thread count, what failures add on top of outputs, prune attribution |
| `examples/failure_vs_output_trace.py` | 5-vertex example: full enumeration tree and where each rule fires |
| `graphs/` | 120 random graphs, 100–1000 vertices, 6 models x 20 (`manifest.csv` lists model, n, m, seed) |
| `results/pilot.csv`, `results/pilot_summary.txt` | Pilot: 6 small graphs (one per model), k = 2, q = 3 and 4 |

## The 7 policies

| Policy | Outputs used | Failures used |
| --- | --- | --- |
| `none` | – | – |
| `own_out` | own task | – |
| `own_fail` | – | own task |
| `own_both` | own task | own task |
| `shared_out` | all threads | – |
| `shared_fail` | – | all threads |
| `shared_both` | all threads | all threads |

Outputs are checked before failures, so `fail_prunes` counts only prunes no visible output could make.
Main comparison: `shared_both` vs `shared_out`.

## Running on a many-core server

```bash
git clone https://github.com/wajidmanzoor/failure-aware-k-plex && cd failure-aware-k-plex
python3 scripts/test_correct.py                      # ~5 min, expect 0 mismatches
python3 scripts/run_all.py --workers 120             # all graphs; settings 2:3 2:4 3:5; threads 1 16 all
python3 scripts/analyze.py results/results.csv > results/summary.txt
```

Python 3.10+ (uses `int.bit_count`), standard library only. `run_all.py` resumes if interrupted.
Useful options: `--settings 2:3 2:4`, `--threads 1 16 all`, `--max-n 500`, `--graphs 4` (first N per model),
`--cap 5000000` (node cap per run), `--no-measure-saved` (skip counting the subtree each failure prune skipped; faster).

## Columns in results CSV

`nodes` search nodes entered (pruned ones included) · `dead_nodes` nodes whose subtree has no output ·
`dead_leaves` leaves with an excluded vertex that fits · `size_prunes` cut by the size bound ·
`out_prunes` cut by an output · `fail_prunes` cut by a failure (no output could) · `fail_prunes_same/other`
source of that failure (same task or another) · `saved_by_fail` nodes a plain search would have visited
below those prunes · `fail_prunes_leafonly` prunes that skipped just one node · `ticks` simulated steps ·
`agree` all policies produced identical outputs.

## Pilot result (6 graphs, k = 2)

At 1 thread failures add nothing (as the theory says). With one thread per seed task, shared failures
cut 0.05% of nodes beyond shared outputs and win back 6–10% of the pruning that sharing outputs loses to
parallelism; 96% of failure prunes reuse the same task's failure and about 77% skip a single leaf.
The full run (120 graphs, k = 3 included) is needed before drawing conclusions.
