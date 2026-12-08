"""Deterministic simulation of parallel maximal k-plex enumeration with shared pruning information.

Framework (identical to kplex/reference_enum.py, the verified sequential enumerator):
  (q-k)-core reduction; one task per seed vertex in degeneracy order with
  S = {seed}, C = later vertices within 2 hops, X = earlier vertices within 2 hops;
  size upper bound |S| + min_{u in S}(|C & N(u)| + k - miss(u, S)) < q  ->  size prune.

Parallelism is simulated, not real: P virtual threads; each tick every busy thread advances
its task by exactly one search node; an idle thread takes the next task in degeneracy order.
A result found at tick t is visible to its own task at once and to other tasks from tick t + delay.

Pruning information, each used at one of three scopes ('none' | 'own' | 'shared'):
  outputs   K (maximal k-plexes found):   prune a node if S|C subset of K and X & K != 0
  failures  (F, W) (dead leaves, W = X):  prune a node if S|C subset of F and X & W != 0
Both rules are sound by heredity. Outputs are checked before failures, so a failure prune is
counted only when no visible output could have made it (the marginal value of failures).

Counters: nodes (every node entered, pruned ones included), dead_nodes (nodes whose subtree yields
no output, pruned ones included), dead_leaves (C empty, X non-empty), size_prunes, out_prunes,
fail_prunes split by source task (same / other), and, if measure_saved is on, the number of nodes a
plain search would have visited below each failure-pruned node.
"""
import heapq


class Cap(Exception):
    pass


def pc(x):
    return x.bit_count()


def read_edgelist(path):
    edges, n = [], 0
    with open(path) as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            u, v = map(int, line.split()[:2])
            edges.append((u, v)); n = max(n, u + 1, v + 1)
    adj = [0] * n
    for u, v in edges:
        if u != v:
            adj[u] |= 1 << v; adj[v] |= 1 << u
    return n, adj


SCOPES = ("none", "own", "shared")
POLICIES = {  # name: (output scope, failure scope)
    "none": ("none", "none"),
    "own_out": ("own", "none"),
    "own_fail": ("none", "own"),
    "own_both": ("own", "own"),
    "shared_out": ("shared", "none"),
    "shared_fail": ("none", "shared"),
    "shared_both": ("shared", "shared"),
}


class Store:
    """Published items, indexed by member vertex so a subset test only scans items containing S's rarest vertex."""

    def __init__(self, n):
        self.items = []          # (mask, wit_mask_or_None, task, visible_to_others_tick)
        self.by_v = [[] for _ in range(n)]

    def add(self, mask, wit, task, vis):
        i = len(self.items)
        self.items.append((mask, wit, task, vis))
        m = mask
        while m:
            b = m & -m; m ^= b
            self.by_v[b.bit_length() - 1].append(i)


class Sim:
    def __init__(self, n, adj, k, q, policy="none", threads=1, delay=1, cap=None, measure_saved=False,
                 saved_cap=200_000):
        assert q >= 2 * k - 1
        self.n, self.adj, self.k, self.q = n, adj, k, q
        self.out_scope, self.fail_scope = POLICIES[policy]
        self.threads, self.delay, self.cap = threads, delay, cap
        self.measure_saved, self.saved_cap = measure_saved, saved_cap
        self.outs, self.fails = Store(n), Store(n)
        self.out = []
        self.tick = 0
        self.c = dict(nodes=0, dead_nodes=0, dead_leaves=0, size_prunes=0, out_prunes=0,
                      fail_prunes=0, fail_prunes_same=0, fail_prunes_other=0,
                      saved_by_fail=0, fail_prunes_leafonly=0, saved_capped=0, checks=0)

    # ---------- framework helpers (as in reference_enum.py) ----------
    def core(self):
        adj, need = self.adj, self.q - self.k
        alive = (1 << self.n) - 1
        changed = True
        while changed:
            changed = False
            a = alive
            while a:
                b = a & -a; v = b.bit_length() - 1; a ^= b
                if pc(adj[v] & alive) < need:
                    alive &= ~b; changed = True
        return alive

    def degeneracy_order(self, alive):
        adj, deg = self.adj, {}
        a = alive
        while a:
            b = a & -a; v = b.bit_length() - 1; a ^= b
            deg[v] = pc(adj[v] & alive)
        order, rem = [], alive
        h = [(d, v) for v, d in deg.items()]; heapq.heapify(h)
        while h:
            d, v = heapq.heappop(h)
            if not rem >> v & 1 or d != deg[v]:
                continue
            order.append(v); rem &= ~(1 << v)
            nb = adj[v] & rem
            while nb:
                b = nb & -nb; u = b.bit_length() - 1; nb ^= b
                deg[u] -= 1; heapq.heappush(h, (deg[u], u))
        return order

    def sat_mask(self, S):
        k, adj, m, s = self.k, self.adj, 0, S
        while s:
            b = s & -s; v = b.bit_length() - 1; s ^= b
            if pc(S & ~adj[v]) == k:
                m |= b
        return m

    def compatible(self, S, sat, cand):
        k, adj, res, c = self.k, self.adj, 0, cand
        while c:
            b = c & -c; u = b.bit_length() - 1; c ^= b
            if pc((S | b) & ~adj[u]) <= k and (sat & ~adj[u]) == 0:
                res |= b
        return res

    def upper_bound(self, S, C):
        k, adj, best, s = self.k, self.adj, pc(C), S
        while s:
            b = s & -s; u = b.bit_length() - 1; s ^= b
            t = pc(C & adj[u]) + k - pc(S & ~adj[u])
            if t < best:
                best = t
        return pc(S) + best

    # ---------- pruning lookups ----------
    def _lookup(self, store, scope, S, C, X, task, need_wit):
        """Return (item task id) of a visible item that prunes this node, else None."""
        if scope == "none" or X == 0:
            return None
        U = S | C
        best, s = None, S
        while s:                                   # scan items containing S's rarest vertex
            b = s & -s; v = b.bit_length() - 1; s ^= b
            lst = store.by_v[v]
            if best is None or len(lst) < len(best):
                best = lst
        if not best:
            return None
        now = self.tick
        for i in reversed(best):                   # newest first
            mask, wit, t, vis = store.items[i]
            if t != task:
                if scope == "own" or vis > now:
                    continue
            self.c["checks"] += 1
            if U & ~mask:
                continue
            if X & (wit if need_wit else mask):
                return t
        return None

    def _count_plain(self, S, C, X):
        """Nodes a plain search (size bound only) would visit from this node; capped."""
        cnt = 0
        stack = [(S, C, X)]
        while stack:
            S, C, X = stack.pop()
            cnt += 1
            if cnt >= self.saved_cap:
                self.c["saved_capped"] += 1
                return cnt
            if self.upper_bound(S, C) < self.q or C == 0:
                continue
            kids, it = [], C
            while it:
                b = it & -it; it ^= b
                S2 = S | b; sat2 = self.sat_mask(S2)
                kids.append((S2, self.compatible(S2, sat2, C & ~b), self.compatible(S2, sat2, X)))
                C &= ~b; X |= b
            stack.extend(reversed(kids))
        return cnt

    # ---------- the search, one node per yield ----------
    def search(self, S, C, X, task):
        c = self.c
        c["nodes"] += 1
        if self.cap and c["nodes"] > self.cap:
            raise Cap()
        yield
        if self.upper_bound(S, C) < self.q:
            c["size_prunes"] += 1; c["dead_nodes"] += 1
            return 0
        if self._lookup(self.outs, self.out_scope, S, C, X, task, False) is not None:
            c["out_prunes"] += 1; c["dead_nodes"] += 1
            return 0
        src = self._lookup(self.fails, self.fail_scope, S, C, X, task, True)
        if src is not None:
            c["fail_prunes"] += 1; c["dead_nodes"] += 1
            c["fail_prunes_same" if src == task else "fail_prunes_other"] += 1
            if self.measure_saved:
                saved = self._count_plain(S, C, X)
                c["saved_by_fail"] += saved
                if saved == 1:
                    c["fail_prunes_leafonly"] += 1
            return 0
        if C == 0:
            if X == 0:
                self.out.append(S)
                self.outs.add(S, None, task, self.tick + self.delay)
                return 1
            c["dead_leaves"] += 1; c["dead_nodes"] += 1
            self.fails.add(S, X, task, self.tick + self.delay)
            return 0
        found, it = 0, C
        while it:
            b = it & -it; it ^= b
            S2 = S | b
            sat2 = self.sat_mask(S2)
            found += yield from self.search(S2, self.compatible(S2, sat2, C & ~b), self.compatible(S2, sat2, X), task)
            C &= ~b; X |= b
        if found == 0:
            c["dead_nodes"] += 1
        return found

    # ---------- scheduler ----------
    def run(self):
        alive = self.core()
        order = self.degeneracy_order(alive)
        later = [0] * self.n
        acc = 0
        for v in reversed(order):
            later[v] = acc; acc |= 1 << v
        adj = self.adj
        tasks = []
        for v in order:
            two = adj[v] & alive
            t = two
            while t:
                b = t & -t; u = b.bit_length() - 1; t ^= b
                two |= adj[u]
            two &= alive & ~(1 << v)
            tasks.append((v, 1 << v, two & later[v], two & ~later[v]))
        P = len(tasks) if self.threads in (None, 0, "all") else int(self.threads)
        P = max(1, min(P, len(tasks))) if tasks else 1
        queue = list(reversed(tasks))
        running = []
        self.tick = 0
        while queue or running:
            while queue and len(running) < P:
                v, S, C, X = queue.pop()
                running.append(self.search(S, C, X, v))
            nxt = []
            for g in running:
                try:
                    next(g)
                    nxt.append(g)
                except StopIteration:
                    pass
            running = nxt
            self.tick += 1
        self.c["ticks"] = self.tick
        self.c["threads"] = P
        self.c["tasks"] = len(tasks)
        self.c["memo_outputs"] = len(self.outs.items)
        self.c["memo_failures"] = len(self.fails.items)
        return self
