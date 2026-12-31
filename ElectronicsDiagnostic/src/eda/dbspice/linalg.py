"""Sparse LU for MNA systems (unsymmetric, structurally zero diagonals).

Port of src/spice/sparse.ts (DEADBOARD): right-looking Gaussian elimination
with Markowitz pivot selection under a relative threshold (Kundert's Sparse
1.3 style). The pivot sequence found on the first factorisation is reused on
later Newton iterations and only re-searched when a cached pivot fails.
"""
from __future__ import annotations

from typing import Dict, List, Set, Tuple

THRESHOLD = 1e-3
TINY = 1e-300
SEARCH_COLS = 4


class SparseMatrix:
    """Row-major sparse matrix; negative indices (ground) are dropped."""

    __slots__ = ("n", "rows")

    def __init__(self, n: int):
        self.n = n
        self.rows: List[Dict[int, float]] = [dict() for _ in range(n)]

    def add(self, i: int, j: int, v: float) -> None:
        if i < 0 or j < 0 or v == 0:
            return
        r = self.rows[i]
        r[j] = r.get(j, 0.0) + v

    def get(self, i: int, j: int) -> float:
        return self.rows[i].get(j, 0.0) if 0 <= i < self.n else 0.0

    def clear(self) -> None:
        for r in self.rows:
            r.clear()

    def nnz(self) -> int:
        return sum(len(r) for r in self.rows)


class SparseLU:
    """Markowitz-pivot LU with cached pivot order."""

    def __init__(self):
        self._pr: List[int] = []
        self._pc: List[int] = []

    def reset(self) -> None:
        self._pr = []
        self._pc = []

    def solve(self, A: SparseMatrix, b: List[float]) -> Tuple[List[float], List[int]]:
        """Solve A·x = b. Destructive on A and b. Returns (x, singular_cols)."""
        n = A.n
        rows = A.rows
        col_rows: List[Set[int]] = [set() for _ in range(n)]
        for i in range(n):
            for j in rows[i]:
                col_rows[j].add(i)

        row_active = bytearray(b"\x01" * n)
        col_active = bytearray(b"\x01" * n)
        active_cols = list(range(n))
        col_pos = list(range(n))

        def drop_col(c: int) -> None:
            col_active[c] = 0
            p = col_pos[c]
            last = active_cols.pop()
            if last != c:
                active_cols[p] = last
                col_pos[last] = p

        reuse = len(self._pr) == n and n > 0
        pr = self._pr if reuse else [0] * n
        pc = self._pc if reuse else [0] * n
        dead = bytearray(n)
        singular: List[int] = []
        searching = not reuse

        def col_max(c: int) -> float:
            m = 0.0
            for i in col_rows[c]:
                v = abs(rows[i].get(c, 0.0))
                if v > m:
                    m = v
            return m

        for k in range(n):
            r = c = -1
            if not searching:
                cr, cc = pr[k], pc[k]
                if row_active[cr] and col_active[cc]:
                    a = abs(rows[cr].get(cc, 0.0))
                    if a > TINY and a >= THRESHOLD * col_max(cc):
                        r, c = cr, cc
                if r < 0:
                    searching = True
            if searching:
                # Markowitz: the few sparsest active columns, then the entry
                # with the smallest (rowcount-1)(colcount-1) passing the test.
                cand: List[int] = []
                for cj in active_cols:
                    cnt = len(col_rows[cj])
                    if len(cand) < SEARCH_COLS:
                        cand.append(cj)
                        cand.sort(key=lambda x: len(col_rows[x]))
                    elif cnt < len(col_rows[cand[SEARCH_COLS - 1]]):
                        cand[SEARCH_COLS - 1] = cj
                        cand.sort(key=lambda x: len(col_rows[x]))
                    if (cnt <= 1 and cand and len(col_rows[cand[0]]) <= 1
                            and cnt == 1):
                        break
                best = float("inf")
                best_mag = 0.0
                for cj in cand:
                    cmax = col_max(cj)
                    if cmax <= TINY:
                        continue
                    ccnt = len(col_rows[cj]) - 1
                    for i in col_rows[cj]:
                        a = abs(rows[i].get(cj, 0.0))
                        if a < THRESHOLD * cmax:
                            continue
                        cost = (len(rows[i]) - 1) * ccnt
                        if cost < best or (cost == best and a > best_mag):
                            best, best_mag, r, c = cost, a, i, cj
                    if best == 0:
                        break
                if r < 0:
                    # Full scan fallback.
                    for cj in active_cols:
                        cmax = col_max(cj)
                        if cmax <= TINY:
                            continue
                        for i in col_rows[cj]:
                            a = abs(rows[i].get(cj, 0.0))
                            if a < THRESHOLD * cmax:
                                continue
                            cost = (len(rows[i]) - 1) * (len(col_rows[cj]) - 1)
                            if cost < best:
                                best, r, c = cost, i, cj
                if r < 0:
                    # Singular: retire an empty column with the emptiest row.
                    c = active_cols[0] if active_cols else 0
                    best_row, best_size = -1, float("inf")
                    for i in range(n):
                        if row_active[i] and len(rows[i]) < best_size:
                            best_size = len(rows[i])
                            best_row = i
                    r = best_row
                    dead[k] = 1
                    singular.append(c)

            pr[k], pc[k] = r, c
            if not dead[k]:
                row_r = rows[r]
                piv = row_r.get(c, 0.0)
                br = b[r]
                for i in list(col_rows[c]):
                    if i == r:
                        continue
                    row_i = rows[i]
                    f = row_i.get(c, 0.0) / piv
                    del row_i[c]
                    for j, v in row_r.items():
                        if j == c:
                            continue
                        old = row_i.get(j)
                        if old is None:
                            row_i[j] = -f * v
                            col_rows[j].add(i)
                        else:
                            row_i[j] = old - f * v
                    b[i] -= f * br
            row_active[r] = 0
            for j in list(rows[r].keys()):
                col_rows[j].discard(r)
            col_rows[c].clear()
            drop_col(c)

        self._pr, self._pc = pr, pc

        x = [0.0] * n
        for k in range(n - 1, -1, -1):
            r, c = pr[k], pc[k]
            if dead[k]:
                x[c] = 0.0
                continue
            s = b[r]
            piv = 0.0
            for j, v in rows[r].items():
                if j == c:
                    piv = v
                else:
                    s -= v * x[j]
            x[c] = s / piv if piv else 0.0
        if singular:
            self.reset()
        return x, singular
