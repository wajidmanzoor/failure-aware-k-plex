"""Summarise a results CSV from run_all.py.

For each setting (k, q) and thread count, over graphs where every policy finished:
  * total nodes and dead nodes per policy, and reductions vs 'none'
  * what failures add on top of outputs: shared_both vs shared_out, own_both vs own_out
  * gap recovered: how much of the loss from parallelism (shared_out at P threads vs at 1 thread)
    shared failures win back
  * failure-only prunes: same-task vs other-task source, nodes saved, share that saved only a leaf
Usage: python3 scripts/analyze.py [results/results.csv]
"""
import csv, sys
from collections import defaultdict

path = sys.argv[1] if len(sys.argv) > 1 else "results/results.csv"
R = list(csv.DictReader(open(path)))
POL = ["none", "own_out", "own_fail", "own_both", "shared_out", "shared_fail", "shared_both"]
by = defaultdict(dict)
for r in R:
    by[(r["graph"], r["k"], r["q"], r["threads_req"] if "threads_req" in r else r["threads"])][r["policy"]] = r
bad = [k for k, v in by.items() if any(x.get("agree") == "NO" for x in v.values())]
print(f"{len(R)} rows, {len(by)} jobs, output disagreements: {len(bad)}")

seq_shared_out = {}
for (g, k, q, t), v in by.items():
    if t == "1" and "shared_out" in v and v["shared_out"]["status"] == "ok":
        seq_shared_out[(g, k, q)] = int(v["shared_out"]["nodes"])

groups = defaultdict(list)
for (g, k, q, t), v in by.items():
    if all(p in v and v[p]["status"] == "ok" for p in POL):
        groups[(k, q, t)].append((g, v))


def tot(L, p, col="nodes"):
    return sum(int(v[p][col]) for _, v in L)


def pct(a, b):
    return 100.0 * (a - b) / a if a else 0.0


order = lambda t: (0, int(t)) if t.isdigit() else (1, 0)
for key in sorted(groups, key=lambda x: (x[0], x[1], order(x[2]))):
    k, q, t = key
    L = groups[key]
    print(f"\n== k={k} q={q} threads={t}  ({len(L)} graphs) ==")
    base = tot(L, "none")
    print(f"{'policy':12}{'nodes':>12}{'vs none':>9}{'dead nodes':>12}")
    for p in POL:
        print(f"{p:12}{tot(L, p):>12,}{pct(base, tot(L, p)):>8.2f}%{tot(L, p, 'dead_nodes'):>12,}")
    so, sb, oo, ob = tot(L, "shared_out"), tot(L, "shared_both"), tot(L, "own_out"), tot(L, "own_both")
    print(f"failures on top of shared outputs: {pct(so, sb):.3f}% fewer nodes ({so - sb:,} nodes)")
    print(f"failures on top of own outputs:    {pct(oo, ob):.3f}% fewer nodes ({oo - ob:,} nodes)")
    seq = sum(seq_shared_out.get((g, k, q), 0) for g, _ in L)
    if seq and t != "1":
        gap = so - seq
        print(f"parallel loss of shared outputs vs 1 thread: {gap:,} nodes; recovered by failures: "
              f"{(so - sb):,} ({100.0 * (so - sb) / gap if gap > 0 else 0:.1f}%)")
    fp = tot(L, "shared_both", "fail_prunes")
    if fp:
        same, other = tot(L, "shared_both", "fail_prunes_same"), tot(L, "shared_both", "fail_prunes_other")
        saved, leaf = tot(L, "shared_both", "saved_by_fail"), tot(L, "shared_both", "fail_prunes_leafonly")
        print(f"failure-only prunes (shared_both): {fp:,}  same task {same:,} / other task {other:,}  "
              f"nodes saved {saved:,} ({saved / fp:.2f} per prune)  leaf-only {100.0 * leaf / fp:.0f}%")
    else:
        print("failure-only prunes (shared_both): 0")
