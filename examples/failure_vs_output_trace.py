"""Original failure-aware idea on the 5-vertex example (k = 2).

Graph (a=1, b=2, c=3, d=4, x=5): edges 1-2, 2-3, 3-4, 4-1, 5-1, 5-2, 5-3; missing 1-3, 2-4, 4-5.
Runs the plain Bron-Kerbosch-style search (S, C, X) in vertex order 1..5, prints every node with
its candidate/excluded sets and why candidates were removed, then replays the tree to show where
  * the FAILURE rule  (stored dead leaf F with witness w: prune if S u C subset of F and w in X)
  * the OUTPUT rule   (found maximal K: prune if S u C subset of K and some vertex of K in X)
would fire. Every node the failure rule hits is also hit by the output rule (sequential search).
"""
k = 2
E = [(1, 2), (2, 3), (3, 4), (4, 1), (5, 1), (5, 2), (5, 3)]
V = [1, 2, 3, 4, 5]
adj = {v: set() for v in V}
for u, w in E:
    adj[u].add(w); adj[w].add(u)


def miss(v, S):                       # non-neighbours of v in S, counting v itself
    return sum(1 for w in S if w != v and w not in adj[v]) + 1


def compat(S, u):
    T = S | {u}
    return all(miss(w, T) <= k for w in T)


def why(S, v, u):
    S2 = S | {v}
    if compat(S2, u):
        return None
    if miss(u, S2 | {u}) > k:
        return f"{u} would miss more than {k - 1} other(s)"
    for w in sorted(S2):
        if w not in adj[u] and miss(w, S2) == k:
            return f"{w} saturated, {u} not adjacent to {w}"


f = lambda s: "{" + ",".join(map(str, sorted(s))) + "}"
rows = []


def rec(S, C, X, d, note):
    status = "" if C else ("OUTPUT" if not X else f"dead ({f(X)} fits)")
    rows.append((d, set(S), set(C), set(X), note, status))
    C = sorted(C)
    for v in list(C):
        rem, C2, X2 = [], set(), set()
        for u in C:
            if u == v:
                continue
            r = why(S, v, u)
            (rem.append(f"C-{u}: {r}") if r else C2.add(u))
        for u in sorted(X):
            r = why(S, v, u)
            (rem.append(f"X-{u}: {r}") if r else X2.add(u))
        rec(S | {v}, C2, X2, d + 1, f"add {v}" + ("; " + "; ".join(rem) if rem else "; nothing removed"))
        C.remove(v); X = X | {v}


rec(set(), set(V), set(), 0, "start")
print("== Plain enumeration ==")
for d, S, C, X, note, st in rows:
    print("  " * d + f"S={f(S)} C={f(C)} X={f(X)} | {note} | {st}")
print(f"nodes={len(rows)} outputs={sum(r[5]=='OUTPUT' for r in rows)} "
      f"dead={sum(r[5].startswith('dead') for r in rows)}")

print("\n== Replay: where each rule would fire ==")
failures, outputs = [], []
for d, S, C, X, note, st in rows:
    fr = [(f(F), w) for F, W in failures for w in W if (S | C) <= F and w in X]
    orr = [f(K) for K in outputs if (S | C) <= K and (X & K)]
    if fr or orr:
        print(f"{f(S):10} S|C={f(S|C):10} failure-rule={fr[:1]} output-rule={orr[:1]}")
    if st == "OUTPUT":
        outputs.append(S)
    elif st.startswith("dead"):
        failures.append((S, X))
