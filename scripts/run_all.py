"""Run the parallel failure-sharing simulation over many graphs, settings, policies and thread counts.

One job = (graph, k, q, threads); it runs all requested policies on that graph and checks that their
output sets agree. Jobs run in a process pool, so use as many workers as you have cores.

Examples (from the repo root):
  python3 scripts/run_all.py --workers 120                        # everything, defaults below
  python3 scripts/run_all.py --workers 8 --graphs 12 --out results/pilot.csv
  python3 scripts/run_all.py --settings 2:3 2:4 --threads 1 16 all --no-measure-saved

Defaults: all graphs in graphs/manifest.csv; settings k:q = 2:3, 2:4, 3:5; threads = 1, 16, all
(all = one thread per seed task); all 7 policies; node cap 5,000,000 per run; saved-node measurement on.
The output CSV is appended to and resumable: jobs already present are skipped.
"""
import argparse, csv, os, sys, time
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from kplex.simulate import Sim, Cap, POLICIES, read_edgelist

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
FIELDS = ["graph", "model", "n", "m", "k", "q", "threads_req", "threads", "policy", "status", "outputs", "nodes",
          "dead_nodes", "dead_leaves", "size_prunes", "out_prunes", "fail_prunes", "fail_prunes_same",
          "fail_prunes_other", "fail_prunes_leafonly", "saved_by_fail", "saved_capped", "memo_outputs",
          "memo_failures", "checks", "ticks", "tasks", "sec", "agree"]


def job(args):
    g, k, q, threads, policies, cap, measure = args
    n, adj = read_edgelist(os.path.join(ROOT, "graphs", g["graph"] + ".edgelist"))
    rows, outs = [], {}
    for pol in policies:
        t0 = time.time()
        s = Sim(n, adj, k, q, pol, threads=threads, cap=cap, measure_saved=measure)
        try:
            s.run(); st = "ok"; outs[pol] = sorted(s.out)
        except Cap:
            st = "cap"
        r = dict(graph=g["graph"], model=g["model"], n=g["n"], m=g["m"], k=k, q=q, threads_req=threads,
                 policy=pol, status=st, outputs=len(s.out) if st == "ok" else "",
                 sec=round(time.time() - t0, 2))
        for key in FIELDS:
            if key in s.c:
                r[key] = s.c[key]
        rows.append(r)
    vals = list(outs.values())
    agree = "" if len(vals) < 2 else ("yes" if all(v == vals[0] for v in vals) else "NO")
    for r in rows:
        r["agree"] = agree
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--graphs", type=int, default=0, help="use only the first N graphs per model (0 = all)")
    ap.add_argument("--settings", nargs="+", default=["2:3", "2:4", "3:5"], help="k:q pairs")
    ap.add_argument("--threads", nargs="+", default=["1", "16", "all"])
    ap.add_argument("--policies", nargs="+", default=list(POLICIES))
    ap.add_argument("--max-n", type=int, default=0, help="skip graphs with more vertices (0 = no limit)")
    ap.add_argument("--cap", type=int, default=5_000_000)
    ap.add_argument("--no-measure-saved", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "results.csv"))
    a = ap.parse_args()

    graphs = list(csv.DictReader(open(os.path.join(ROOT, "graphs", "manifest.csv"))))
    if a.max_n:
        graphs = [g for g in graphs if int(g["n"]) <= a.max_n]
    if a.graphs:
        per, keep = {}, []
        for g in graphs:
            per[g["model"]] = per.get(g["model"], 0) + 1
            if per[g["model"]] <= a.graphs:
                keep.append(g)
        graphs = keep
    done = set()
    if os.path.exists(a.out):
        for r in csv.DictReader(open(a.out)):
            done.add((r["graph"], r["k"], r["q"], r["threads_req"]))
    jobs = []
    for s in a.settings:
        k, q = map(int, s.split(":"))
        for g in graphs:
            for t in a.threads:
                if (g["graph"], str(k), str(q), t) not in done:
                    jobs.append((g, k, q, t, a.policies, a.cap, not a.no_measure_saved))
    jobs.sort(key=lambda j: -int(j[0]["n"]))  # big graphs first for better load balance
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    new = not os.path.exists(a.out)
    print(f"{len(jobs)} jobs, {a.workers} workers -> {a.out}", flush=True)
    with open(a.out, "a", newline="") as fh, Pool(a.workers) as pool:
        w = csv.DictWriter(fh, FIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        for i, rows in enumerate(pool.imap_unordered(job, jobs), 1):
            w.writerows(rows); fh.flush()
            r = rows[0]
            print(f"{i}/{len(jobs)} {r['graph']} k={r['k']} q={r['q']} threads={r['threads_req']}({r.get('threads')}) agree={r['agree']}",
                  flush=True)


if __name__ == "__main__":
    main()
