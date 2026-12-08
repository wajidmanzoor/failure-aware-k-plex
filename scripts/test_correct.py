"""Correctness checks for kplex/simulate.py.

1. Policy 'none' reproduces the verified sequential enumerator (kplex/reference_enum.py) exactly:
   same output set and same node count, for every thread count.
2. Every policy, at every thread count, outputs exactly the same set of maximal k-plexes.
3. Sequential (1 thread): failures add no prune once outputs are shared (theory check).
Run from the repo root: python3 scripts/test_correct.py
"""
import os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from kplex.reference_enum import EnumQ
from kplex.simulate import Sim, POLICIES

random.seed(11)
bad = runs = theory_viol = 0
for t in range(80):
    n = random.randint(8, 22); p = random.choice([0.2, 0.35, 0.5, 0.6]); k = random.choice([2, 3])
    q = random.choice([2 * k - 1, 2 * k, 2 * k + 1])
    adj = [0] * n
    for i in range(n):
        for j in range(i + 1, n):
            if random.random() < p:
                adj[i] |= 1 << j; adj[j] |= 1 << i
    ref = EnumQ(n, adj, k, q, "base").run()
    ref_out = sorted(ref.out)
    for P in (1, 3, "all"):
        for pol in POLICIES:
            s = Sim(n, adj, k, q, pol, threads=P).run(); runs += 1
            if sorted(s.out) != ref_out or len(set(s.out)) != len(s.out):
                bad += 1; print("OUTPUT MISMATCH", t, pol, P)
            if pol == "none" and s.c["nodes"] != ref.nodes:
                bad += 1; print("NODE MISMATCH", t, P, s.c["nodes"], ref.nodes)
            if P == 1 and pol == "shared_both" and s.c["fail_prunes"] > 0:
                theory_viol += 1; print("THEORY: failure prune at P=1", t, s.c["fail_prunes"])
    print("graph", t, "ok", flush=True) if t % 10 == 0 else None
print(f"{runs} runs, {bad} mismatches, {theory_viol} sequential failure prunes")
