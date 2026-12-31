"""Board geometry + connectivity: which pieces of copper are one conductor.

Port of src/geom.ts (Shape/hull distance/Grid) and src/connectivity.ts
(DEADBOARD). The MNT/Jetson demo boards have no zones, no jumpers and no
blobs in their saved state, so the port covers pads, traces, vias and
blobs; zones (pours) fall back to net-name joining (their outline shape
is not stored as filled copper in the pcbfix file).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

V2 = Tuple[float, float]
BB = Tuple[float, float, float, float]  # x0, y0, x1, y1


# ---------------- shapes ----------------

class Shape:
    __slots__ = ("pts", "r", "bb")

    def __init__(self, pts: List[V2], r: float):
        self.pts = pts
        self.r = r
        xs = [p[0] for p in pts] or [0.0]
        ys = [p[1] for p in pts] or [0.0]
        self.bb = (min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + r)


def make_shape(pts: List[V2], r: float) -> Shape:
    return Shape(pts, r)


def _seg_param(p: V2, a: V2, b: V2) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 0:
        return 0.0
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2
    return 0.0 if t < 0 else (1.0 if t > 1 else t)


def point_seg_dist(p: V2, a: V2, b: V2) -> float:
    t = _seg_param(p, a, b)
    return math.hypot(p[0] - a[0] - t * (b[0] - a[0]),
                      p[1] - a[1] - t * (b[1] - a[1]))


def _orient(a: V2, b: V2, c: V2) -> float:
    return ((b[0] - a[0]) * (c[1] - a[1])
            - (b[1] - a[1]) * (c[0] - a[0]))


def seg_seg_dist(a: V2, b: V2, c: V2, d: V2) -> float:
    d1, d2 = _orient(c, d, a), _orient(c, d, b)
    d3, d4 = _orient(a, b, c), _orient(a, b, d)
    if (((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0))
            and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0))):
        return 0.0
    return min(point_seg_dist(a, c, d), point_seg_dist(b, c, d),
               point_seg_dist(c, a, b), point_seg_dist(d, a, b))


def point_in_convex(p: V2, poly: List[V2]) -> bool:
    sign = 0
    for i in range(len(poly)):
        o = _orient(poly[i], poly[(i + 1) % len(poly)], p)
        if o == 0:
            continue
        s = 1 if o > 0 else -1
        if sign == 0:
            sign = s
        elif s != sign:
            return False
    return True


def _edge_count(n: int) -> int:
    return 1 if n <= 2 else n


def hull_dist(A: List[V2], B: List[V2]) -> float:
    """Distance between the convex hulls of two point sets (0 = overlap)."""
    if len(A) >= 3 and point_in_convex(B[0], A):
        return 0.0
    if len(B) >= 3 and point_in_convex(A[0], B):
        return 0.0
    na, nb = _edge_count(len(A)), _edge_count(len(B))
    m = math.inf
    for i in range(na):
        a0, a1 = A[i], A[(i + 1) % len(A)]
        for j in range(nb):
            d = seg_seg_dist(a0, a1, B[j], B[(j + 1) % len(B)])
            if d < m:
                m = d
                if m == 0:
                    return 0.0
    return m


def shape_gap(A: Shape, B: Shape) -> float:
    return hull_dist(A.pts, B.pts) - A.r - B.r


def point_in_polygon(p: V2, poly: List[V2]) -> bool:
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        if ((poly[i][1] > p[1]) != (poly[j][1] > p[1])) and \
           (p[0] < (poly[j][0] - poly[i][0]) * (p[1] - poly[i][1]) /
            (poly[j][1] - poly[i][1] + 1e-300) + poly[i][0]):
            inside = not inside
        j = i
    return inside


class _BoolMask(list):
    """v1.1.13: the numpy-free fallback of ``points_in_polygon_np`` must
    honor the same contract as the ndarray path. The scalar fallback used
    to return a bare list while its only caller called ``.any()`` on it,
    so on pour-heavy boards (the MNT Reform 2 motherboard sample: 692
    copper islands) `repair load` crashed with 'list' object has no
    attribute 'any' the moment numpy was unavailable (round-8 audit)."""

    def any(self) -> bool:  # mirrors numpy's boolean-mask API
        return any(self)


def points_in_polygon_np(pts, poly) -> "np.ndarray":
    """Vectorized point-in-polygon (ray casting) for many points at once.

    ``pts``: (N, 2) float array; ``poly``: (M, 2) array of the outline.
    Returns a boolean (N,) mask. Falls back to the scalar loop if numpy
    is unavailable.
    """
    try:
        import numpy as _np
    except ImportError:
        return _BoolMask(point_in_polygon((float(p[0]), float(p[1])), poly)
                         for p in pts)
    P = _np.asarray(pts, dtype=float)          # (N, 2)
    Q = _np.asarray(poly, dtype=float)         # (M, 2)
    x = P[:, 0][:, None]                       # (N, 1)
    y = P[:, 1][:, None]                       # (N, 1)
    x1, y1 = Q[:, 0][None, :], Q[:, 1][None, :]        # (1, M)
    Qr = _np.roll(Q, -1, axis=0)                       # (M, 2)
    x2, y2 = Qr[:, 0][None, :], Qr[:, 1][None, :]      # (1, M)
    # edge crosses the point's scanline
    cond = (y1 > y) != (y2 > y)                # (N, M)
    with _np.errstate(divide="ignore", invalid="ignore"):
        xint = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-300) + x1
    crossings = cond & (x < xint)
    return (crossings.sum(axis=1) % 2) == 1


# ---------------- spatial grid ----------------

class Grid:
    """Uniform grid for bounding-box broad-phase queries."""

    def __init__(self, bb: BB, cell: float, capacity: int):
        w = max(bb[2] - bb[0], 1e-3)
        h = max(bb[3] - bb[1], 1e-3)
        self.cs = max(cell, w / 512, h / 512)
        self.x0, self.y0 = bb[0], bb[1]
        self.nx = max(1, math.ceil(w / self.cs))
        self.ny = max(1, math.ceil(h / self.cs))
        self.cells: Dict[int, List[int]] = {}

    def _ix(self, x: float) -> int:
        return min(self.nx - 1, max(0, math.floor((x - self.x0) / self.cs)))

    def _iy(self, y: float) -> int:
        return min(self.ny - 1, max(0, math.floor((y - self.y0) / self.cs)))

    def insert(self, item_id: int, bb: BB) -> None:
        i0, i1 = self._ix(bb[0]), self._ix(bb[2])
        j0, j1 = self._iy(bb[1]), self._iy(bb[3])
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                self.cells.setdefault(j * self.nx + i, []).append(item_id)

    def query(self, bb: BB) -> List[int]:
        i0, i1 = self._ix(bb[0]), self._ix(bb[2])
        j0, j1 = self._iy(bb[1]), self._iy(bb[3])
        out: List[int] = []
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                out += self.cells.get(j * self.nx + i, [])
        return out


# ---------------- union-find ----------------

def _find(parent: List[int], i: int) -> int:
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def _union(parent: List[int], a: int, b: int) -> None:
    a, b = _find(parent, a), _find(parent, b)
    if a != b:
        parent[max(a, b)] = min(a, b)


# ---------------- copper items + connectivity ----------------

class CuItem:
    __slots__ = ("kind", "layers", "shape", "net", "comp", "pi")

    def __init__(self, kind, layers, shape, net=None, comp=None, pi=None):
        self.kind = kind      # pad | trace | via | blob
        self.layers = layers  # bitmask 1=F 2=B 3=both
        self.shape = shape
        self.net = net
        self.comp = comp
        self.pi = pi


class Conn:
    def __init__(self, items, net, net_names, net_items, grid, pad_item,
                 trace_item, via_item, blob_item, net_count):
        self.items = items
        self.net = net
        self.net_names = net_names
        self.net_items = net_items
        self.grid = grid
        self.pad_item = pad_item      # comp ref → [item idx per pad]
        self.trace_item = trace_item  # trace id → item idx
        self.via_item = via_item
        self.blob_item = blob_item
        self.net_count = net_count


def _pad_radius(p: dict) -> float:
    m = min(p["size"][0], p["size"][1]) / 2
    shape = p.get("shape", "roundrect")
    if shape in ("circle", "oval"):
        return m
    if shape == "roundrect":
        return m * 0.25
    return 0.0


def _rot(pt: V2, deg: float) -> V2:
    a = math.radians(deg)
    cs, sn = math.cos(a), math.sin(a)
    return (pt[0] * cs - pt[1] * sn, pt[0] * sn + pt[1] * cs)


def pad_shape(c: dict, p: dict) -> Shape:
    """World-space shape of a pad (port of model.padShape)."""
    at = _rot(p["at"], c.get("rot", 0))
    w = (c["at"][0] + at[0], c["at"][1] + at[1])
    r = c.get("rot", 0) + p.get("rot", 0)
    hx, hy = p["size"][0] / 2, p["size"][1] / 2
    a = math.radians(r)
    cs, sn = math.cos(a), math.sin(a)

    def tr(x, y):
        return (w[0] + x * cs - y * sn, w[1] + x * sn + y * cs)

    shape = p.get("shape", "roundrect")
    if shape == "circle":
        return make_shape([w], min(hx, hy))
    if shape == "oval":
        if abs(hx - hy) < 1e-6:
            return make_shape([w], hx)
        if hx > hy:
            return make_shape([tr(-(hx - hy), 0), tr(hx - hy, 0)], hy)
        return make_shape([tr(0, -(hy - hx)), tr(0, hy - hx)], hx)
    rr = _pad_radius(p)
    x, y = hx - rr, hy - rr
    return make_shape([tr(-x, -y), tr(x, -y), tr(x, y), tr(-x, y)], rr)


def _side_mask(s: str) -> int:
    return 1 if s == "F" else 2


def _pad_mask(p: dict) -> int:
    layers = p.get("layers", "F")
    if layers == "FB":
        return 3
    return _side_mask(layers)


def build_connectivity(board: dict) -> Conn:
    """Union all touching copper into nets (port of connectivity.ts)."""
    items: List[CuItem] = []
    pad_item: Dict[str, List[int]] = {}
    trace_item: Dict[str, int] = {}
    via_item: Dict[str, int] = {}
    blob_item: Dict[str, int] = {}
    zone_item: List[int] = []
    traced_nets = set()
    hidden_nets = set(board.get("hiddenCopperNets") or [])
    estimated = bool(board.get("estimatedPads"))

    for c in board.get("components", []):
        idx = []
        for pi, p in enumerate(c.get("pads", [])):
            idx.append(len(items))
            items.append(CuItem("pad", _pad_mask(p), pad_shape(c, p),
                                p.get("net"), c.get("ref"), pi))
        pad_item[c["ref"]] = idx
    for t in board.get("traces", []):
        if t.get("net"):
            traced_nets.add(t["net"])
        trace_item[t["id"]] = len(items)
        items.append(CuItem("trace", _side_mask(t["layer"]),
                            make_shape([tuple(t["a"]), tuple(t["b"])],
                                       t["w"] / 2), t.get("net")))
    for v in board.get("vias", []):
        via_item[v["id"]] = len(items)
        items.append(CuItem("via", 3, make_shape([tuple(v["at"])], v["d"] / 2),
                            v.get("net")))
    for b in board.get("blobs", []):
        blob_item[b["id"]] = len(items)
        items.append(CuItem("blob", _side_mask(b["layer"]),
                            make_shape([tuple(b["at"])], b["r"])))
    for z in board.get("zones", []):
        poly = [tuple(p) for p in (z.get("poly") or [])]
        if len(poly) < 3:
            continue
        if z.get("net"):
            traced_nets.add(z["net"])
        zone_item.append(len(items))
        # a zone's stored shape is its outline; its fill covers the polygon
        items.append(CuItem("zone", _side_mask(z.get("layer", "F")),
                            make_shape(poly, 0.0), z.get("net")))

    n = len(items)
    bb = [-5.0, -5.0, board.get("w", 50) + 5, board.get("h", 30) + 5]
    for it in items:
        b = it.shape.bb
        bb = [min(bb[0], b[0]), min(bb[1], b[1]),
              max(bb[2], b[2]), max(bb[3], b[3])]
    area = (bb[2] - bb[0]) * (bb[3] - bb[1])
    grid = Grid(bb, max(1.5, math.sqrt(area / max(1, n)) * 1.5), n)
    for i, it in enumerate(items):
        grid.insert(i, it.shape.bb)

    def zone_touches(zone: CuItem, other: CuItem) -> bool:
        """A pour connects an item when the item's shape points sit inside
        it or its outline passes within 0.01 mm (thermal-relief spokes)."""
        poly = zone.shape.pts
        obb = other.shape.bb
        zbb = zone.shape.bb
        if (obb[0] > zbb[2] or obb[2] < zbb[0]
                or obb[1] > zbb[3] or obb[3] < zbb[1]):
            return False
        if points_in_polygon_np(other.shape.pts, poly).any():
            return True
        # edge pass: does any polygon edge come within 0.01 mm of the item?
        e = 0.02
        try:
            import numpy as _np
            Q = _np.asarray(poly, dtype=float)
            Qr = _np.roll(Q, -1, axis=0)
            ax, ay = Q[:, 0], Q[:, 1]
            bx, by = Qr[:, 0], Qr[:, 1]
            keep = (( _np.maximum(ax, bx) >= obb[0] - e)
                    & (_np.minimum(ax, bx) <= obb[2] + e)
                    & (_np.maximum(ay, by) >= obb[1] - e)
                    & (_np.minimum(ay, by) <= obb[3] + e))
            for a, b in zip(Q[keep], Qr[keep]):
                if shape_gap(make_shape([(float(a[0]), float(a[1])),
                                         (float(b[0]), float(b[1]))], 0.0),
                             other.shape) <= 0.01:
                    return True
        except ImportError:
            npoly = len(poly)
            for k in range(npoly):
                a, b = poly[k], poly[(k + 1) % npoly]
                if (max(a[0], b[0]) < obb[0] - e or min(a[0], b[0]) > obb[2] + e
                        or max(a[1], b[1]) < obb[1] - e
                        or min(a[1], b[1]) > obb[3] + e):
                    continue
                if shape_gap(make_shape([a, b], 0.0), other.shape) <= 0.01:
                    return True
        return False

    parent = list(range(n))
    # Zones first: an item's own grid query is cheap, but a zone's bbox
    # covers many cells, so pair zones directly against the items whose
    # bbox intersects them (same candidate set, one pass, no full grid scan).
    zone_ids = [i for i, it in enumerate(items) if it.kind == "zone"]
    non_zone = [i for i, it in enumerate(items) if it.kind != "zone"]
    for zi in zone_ids:
        Z = items[zi]
        for j in non_zone:
            B = items[j]
            if not (Z.layers & B.layers):
                continue
            if Z.net and B.net and Z.net != B.net:
                continue
            if not zone_touches(Z, B):
                continue
            _union(parent, zi, j)
    for i in non_zone:
        A = items[i]
        if A.kind == "zone":
            continue
        for j in grid.query((A.shape.bb[0] - 1e-6, A.shape.bb[1] - 1e-6,
                             A.shape.bb[2] + 1e-6, A.shape.bb[3] + 1e-6)):
            if j <= i or items[j].kind == "zone":
                continue
            B = items[j]
            if not (A.layers & B.layers):
                continue
            # touching copper is one conductor whatever its labels say
            if (estimated and A.net and B.net and A.net != B.net
                    and A.kind in ("pad", "via") and B.kind in ("pad", "via")):
                continue
            if A.kind == "pad" and B.kind == "pad" and A.comp == B.comp:
                continue
            a, b = A.shape.bb, B.shape.bb
            if (a[0] > b[2] + 1e-6 or b[0] > a[2] + 1e-6
                    or a[1] > b[3] + 1e-6 or b[1] > a[3] + 1e-6):
                continue
            if shape_gap(A.shape, B.shape) <= 1e-6:
                _union(parent, i, j)

    # pads sharing a name in one populated part are internally connected
    for c in board.get("components", []):
        if not c.get("state", {}).get("populated", True):
            continue
        idx = pad_item[c["ref"]]
        cold = set(c.get("state", {}).get("cold") or [])
        first: Dict[str, int] = {}
        for pi, p in enumerate(c.get("pads", [])):
            if pi in cold:
                continue
            f = first.get(p["name"])
            if f is None:
                first[p["name"]] = idx[pi]
            else:
                _union(parent, f, idx[pi])
        # touching pads of one footprint on the same net are one conductor
        for a in range(len(c.get("pads", []))):
            na = c["pads"][a].get("net")
            if not na or a in cold:
                continue
            for b in range(a + 1, len(c["pads"])):
                if (c["pads"][b].get("net") != na
                        or c["pads"][b]["name"] == c["pads"][a]["name"]
                        or b in cold):
                    continue
                A, B = items[idx[a]], items[idx[b]]
                aa, bb2 = A.shape.bb, B.shape.bb
                if (aa[0] > bb2[2] + 1e-6 or bb2[0] > aa[2] + 1e-6
                        or aa[1] > bb2[3] + 1e-6 or bb2[1] > aa[3] + 1e-6):
                    continue
                if shape_gap(A.shape, B.shape) <= 1e-6:
                    _union(parent, idx[a], idx[b])

    # net-name joining for un-traced items (planes) + broken nets
    broken: Dict[str, List[int]] = {}
    for c in board.get("components", []):
        for pi in (c.get("state", {}).get("netBreak") or []):
            nm = c["pads"][pi].get("net") if pi < len(c.get("pads", [])) else None
            idx = pad_item.get(c.get("ref"), [])
            if not nm or pi >= len(idx):
                continue
            broken.setdefault(nm, []).append(idx[pi])
    first_by_net: Dict[str, int] = {}
    broken_members: Dict[str, List[int]] = {}
    for i in range(n):
        it = items[i]
        if it.kind not in ("pad", "via") or not it.net:
            continue
        if it.net in traced_nets and not (it.net in hidden_nets
                                          and (it.kind == "via" or it.layers == 3)):
            continue
        if it.kind == "pad":
            comp = _comp_by_ref(board, it.comp)
            if comp and it.pi in (comp.get("state", {}).get("cold") or []):
                continue
        if it.net in broken:
            broken_members.setdefault(it.net, []).append(i)
            continue
        prev = first_by_net.get(it.net)
        if prev is None:
            first_by_net[it.net] = i
        else:
            _union(parent, prev, i)

    # assign nets
    net = [0] * n
    root_to_net: Dict[int, int] = {}
    net_items: List[List[int]] = []
    for i in range(n):
        r = _find(parent, i)
        k = root_to_net.get(r)
        if k is None:
            k = len(net_items)
            root_to_net[r] = k
            net_items.append([])
        net[i] = k
        net_items[k].append(i)
    net_names: List[str] = []
    for k, lst in enumerate(net_items):
        name = None
        for i in lst:
            if items[i].net:
                name = items[i].net
                break
        if name is None:
            for i in lst:
                if items[i].kind == "pad":
                    name = f"Net-({items[i].comp}-{_comp_pad_name(board, items[i].comp, items[i].pi)})"
                    break
        net_names.append(name or f"Net-{k}")
    return Conn(items, net, net_names, net_items, grid, pad_item,
                trace_item, via_item, blob_item, len(net_items))


def _comp_by_ref(board: dict, ref: Optional[str]):
    if ref is None:
        return None
    for c in board.get("components", []):
        if c["ref"] == ref:
            return c
    return None


def _comp_pad_name(board: dict, ref: Optional[str], pi: int) -> str:
    c = _comp_by_ref(board, ref)
    if c and pi < len(c.get("pads", [])):
        return c["pads"][pi]["name"]
    return "?"


def pin_net(conn: Conn, c: dict, role: str) -> int:
    """Connectivity net of a component's pin by role (port of connectivity.pinNet)."""
    idx = conn.pad_item.get(c["ref"])
    if not idx:
        return -1
    # find the pad whose name is the pin target (considering reversal)
    pad = _role_pad_name(c, role)
    for pi, p in enumerate(c.get("pads", [])):
        if p["name"] == pad:
            cold = set(c.get("state", {}).get("cold") or [])
            if pi in cold:
                return -1
            return conn.net[idx[pi]]
    return -1


def _role_pad_name(c: dict, role: str) -> Optional[str]:
    """Port of model.rolePadName (handles reversed two-terminal parts)."""
    pins = c.get("pins", {}) or {}
    if c.get("state", {}).get("reversed"):
        polar = _polar_roles(c)
        if polar:
            other = polar[1] if role == polar[0] else polar[0]
            return pins.get(other, pins.get(role))
    return pins.get(role)


_POLAR = {"led": ("A", "K"), "diode": ("A", "K"), "battery": ("+", "-"),
          "switch": ("COM", "NO")}


def _polar_roles(c: dict):
    return _POLAR.get(c.get("kind"))


def two_roles(c: dict):
    """Port of model.twoRoles."""
    pr = _polar_roles(c)
    pins = c.get("pins", {}) or {}
    if pr and pr[0] in pins and pr[1] in pins:
        return pr
    keys = list(pins.keys())
    return (keys[0], keys[1]) if len(keys) >= 2 else None
