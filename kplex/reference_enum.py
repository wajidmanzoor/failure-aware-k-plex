"""Maximal k-plex enumeration with size threshold q (q >= 2k-1): baseline vs failure-aware.

Standard framework shared by all variants:
  * (q-k)-core reduction: a vertex of a k-plex of size >= q has degree >= q-k.
  * Seeds in degeneracy order. For seed v: S={v}, C = later vertices within 2 hops,
    X = earlier vertices within 2 hops. (A k-plex of size >= 2k-1 has diameter <= 2,
    so no other vertex can be in, or extend, a k-plex of size >= q containing v.)
  * Size bound: |F| <= |S| + min_{u in S} (|C & N(u)| + k - miss(u, S)), and <= |S|+|C|.
    A node whose bound is < q is a SIZE failure and is pruned.
Variants:
  base : branch over every vertex of C.
  r1   : + prune a node if some x in X can never be blocked (MAXIMALITY failure seen early).
  full : + R2: branch only over the smallest blocking set B(x) over x in X.
Counters: nodes, size_prunes, r1_prunes, dead_leaves (C empty, X non-empty), dead_nodes
(nodes whose subtree yields no output, including pruned ones).
"""
import sys
sys.setrecursionlimit(100000)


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


class EnumQ:
    def __init__(self, n, adj, k, q, variant="base", cap=None):
        assert q >= 2 * k - 1
        self.n, self.adj, self.k, self.q, self.variant, self.cap = n, adj, k, q, variant, cap
        self.out = []
        self.nodes = self.size_prunes = self.r1_prunes = self.dead_leaves = self.dead_nodes = 0

    # ---------- helpers ----------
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
        import heapq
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

    def blocking(self, S, C, x):
        k, adj = self.k, self.adj
        nx = ~adj[x]
        m = pc(S & nx)
        B, feasible = 0, False
        cnx = C & nx
        if pc(cnx) >= k - m:
            feasible = True; B |= cnx
        s = S & nx
        while s:
            b = s & -s; u = b.bit_length() - 1; s ^= b
            cu = C & ~adj[u] & ~b
            if pc(cu) >= k - pc(S & ~adj[u]):
                feasible = True; B |= cu
        c = cnx
        while c:
            b = c & -c; u = b.bit_length() - 1; c ^= b
            if pc(C & ~adj[u] & ~b) >= k - (pc(S & ~adj[u]) + 1):
                feasible = True; B |= b
        return B if feasible else None

    # ---------- search ----------
    def run(self):
        alive = self.core()
        order = self.degeneracy_order(alive)
        pos = {v: i for i, v in enumerate(order)}
        later = [0] * self.n
        acc = 0
        for v in reversed(order):
            later[v] = acc; acc |= 1 << v
        adj = self.adj
        for v in order:
            two = adj[v] & alive
            t = two
            while t:
                b = t & -t; u = b.bit_length() - 1; t ^= b
                two |= adj[u]
            two &= alive & ~(1 << v)
            C = two & later[v]
            X = two & ~later[v]
            self.rec(1 << v, C, X)        # {v, u} is a k-plex for every u when k >= 2
        return self

    def rec(self, S, C, X):
        self.nodes += 1
        if self.cap and self.nodes > self.cap:
            raise Cap()
        if self.upper_bound(S, C) < self.q:
            self.size_prunes += 1; self.dead_nodes += 1
            return 0
        if C == 0:
            if X == 0:
                self.out.append(S)
                return 1
            self.dead_leaves += 1; self.dead_nodes += 1
            return 0
        branch = C
        if self.variant != "base" and X:
            best, xs = None, X
            while xs:
                b = xs & -xs; x = b.bit_length() - 1; xs ^= b
                B = self.blocking(S, C, x)
                if B is None:
                    self.r1_prunes += 1; self.dead_nodes += 1
                    return 0
                if best is None or pc(B) < pc(best):
                    best = B
            if self.variant == "full":
                branch = best
        found, it = 0, branch
        while it:
            b = it & -it; it ^= b
            S2 = S | b
            sat2 = self.sat_mask(S2)
            found += self.rec(S2, self.compatible(S2, sat2, C & ~b), self.compatible(S2, sat2, X))
            C &= ~b; X |= b
        if found == 0:
            self.dead_nodes += 1
        return found
