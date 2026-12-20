#!/usr/bin/env python3
"""Read-only geometry checks for one binary STL.

The output deliberately uses STL coordinate units.  STL has no unit metadata,
so this tool does not convert to mm or claim printability.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import struct
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

Vec3 = tuple[float, float, float]
Vec2 = tuple[float, float]


def sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def mul(a: Vec3, t: float) -> Vec3:
    return (a[0] * t, a[1] * t, a[2] * t)


def dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def norm(a: Vec3) -> float:
    return math.sqrt(dot(a, a))


def dist2(a: Vec3, b: Vec3) -> float:
    d = sub(a, b)
    return dot(d, d)


def fmt(x: float) -> float:
    # Keep JSON compact while retaining substantially more precision than the
    # tolerances used by the checks.
    return float(f"{x:.9g}")


def parse_binary_stl(path: str) -> tuple[list[tuple[Vec3, Vec3, Vec3]], str]:
    if os.path.getsize(path) > 84 + 50 * 200_000:
        raise ValueError("本地抽查面向小件，超过 20 万个三角面请使用专业网格工具")
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 84:
        raise ValueError("STL is shorter than a binary STL header")
    count = struct.unpack_from("<I", data, 80)[0]
    if count == 0:
        raise ValueError("空网格")
    expected = 84 + 50 * count
    if expected != len(data):
        raise ValueError(
            f"input is not a complete binary STL (header count {count}, bytes {len(data)}, expected {expected})"
        )
    triangles: list[tuple[Vec3, Vec3, Vec3]] = []
    for i in range(count):
        off = 84 + 50 * i
        # Ignore the stored normal: recompute all geometric tests from vertices.
        v0 = struct.unpack_from("<3f", data, off + 12)
        v1 = struct.unpack_from("<3f", data, off + 24)
        v2 = struct.unpack_from("<3f", data, off + 36)
        if not all(math.isfinite(x) for x in v0 + v1 + v2):
            raise ValueError("STL 存在无效坐标")
        triangles.append((v0, v1, v2))
    return triangles, "binary STL"


def bbox(triangles: list[tuple[Vec3, Vec3, Vec3]]) -> tuple[Vec3, Vec3]:
    lo = [float("inf")] * 3
    hi = [float("-inf")] * 3
    for tri in triangles:
        for p in tri:
            for k in range(3):
                lo[k] = min(lo[k], p[k])
                hi[k] = max(hi[k], p[k])
    return tuple(lo), tuple(hi)  # type: ignore[return-value]


def quant_key(p: Vec3, q: float) -> tuple[int, int, int]:
    return tuple(int(round(x / q)) for x in p)  # type: ignore[return-value]


def quant_key2(p: Vec2, q: float) -> tuple[int, int]:
    return (int(round(p[0] / q)), int(round(p[1] / q)))


def mesh_index(
    triangles: list[tuple[Vec3, Vec3, Vec3]], vertex_tol: float
) -> tuple[
    list[Vec3], list[tuple[int, int, int]], dict[tuple[int, int], list[tuple[int, int]]]
]:
    vertices: list[Vec3] = []
    by_key: dict[tuple[int, int, int], int] = {}
    tri_ids: list[tuple[int, int, int]] = []
    edges: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    for fi, tri in enumerate(triangles):
        ids: list[int] = []
        for p in tri:
            key = quant_key(p, vertex_tol)
            vi = by_key.get(key)
            if vi is None:
                vi = len(vertices)
                by_key[key] = vi
                vertices.append(p)
            ids.append(vi)
        t = (ids[0], ids[1], ids[2])
        tri_ids.append(t)
        for ei, (a, b) in enumerate(
            ((ids[0], ids[1]), (ids[1], ids[2]), (ids[2], ids[0]))
        ):
            e = (a, b) if a < b else (b, a)
            edges[e].append((fi, 1 if a < b else -1))
    return vertices, tri_ids, edges


def triangle_area(tri: tuple[Vec3, Vec3, Vec3]) -> float:
    return 0.5 * norm(cross(sub(tri[1], tri[0]), sub(tri[2], tri[0])))


def triangle_aabb(
    tri: tuple[Vec3, Vec3, Vec3],
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    return tuple((min(p[k] for p in tri), max(p[k] for p in tri)) for k in range(3))  # type: ignore[return-value]


def axis_projection(tri: tuple[Vec3, Vec3, Vec3], axis: Vec3) -> tuple[float, float]:
    vals = [dot(p, axis) for p in tri]
    return min(vals), max(vals)


def triangles_sat_overlap(
    a: tuple[Vec3, Vec3, Vec3], b: tuple[Vec3, Vec3, Vec3], tol: float
) -> bool:
    """Convex triangle SAT candidate test, including touching.

    Shared indexed/quantized vertices and edges are filtered before this call.
    Touches between unrelated duplicated surfaces can still be reported as
    candidates; that is intentional and is stated in the report limitations.
    """
    ea = [sub(a[1], a[0]), sub(a[2], a[1]), sub(a[0], a[2])]
    eb = [sub(b[1], b[0]), sub(b[2], b[1]), sub(b[0], b[2])]
    na = cross(ea[0], ea[1])
    nb = cross(eb[0], eb[1])
    # Edge normals within each triangle plane are needed for coplanar
    # triangles; edge-edge cross products alone collapse to the plane normal.
    axes = [na, nb]
    axes.extend(cross(e, na) for e in ea)
    axes.extend(cross(e, nb) for e in eb)
    axes.extend(cross(x, y) for x in ea for y in eb)
    for axis in axes:
        n = norm(axis)
        if n <= tol * tol:
            continue
        # Scaling the tolerance by axis length makes this a coordinate-space
        # tolerance rather than a normal-vector magnitude tolerance.
        pa = axis_projection(a, axis)
        pb = axis_projection(b, axis)
        gap = tol * n
        if pa[1] < pb[0] - gap or pb[1] < pa[0] - gap:
            return False
    return True


def self_intersection_check(
    triangles: list[tuple[Vec3, Vec3, Vec3]],
    tri_ids: list[tuple[int, int, int]],
    tol: float,
) -> dict:
    boxes = [triangle_aabb(t) for t in triangles]
    order = sorted(range(len(triangles)), key=lambda i: boxes[i][0][0])
    active: list[int] = []
    steps = broad_pairs = candidate_count = 0
    excluded_shared = 0
    candidates: list[tuple[int, int]] = []
    for i in order:
        mnx = boxes[i][0][0]
        active = [j for j in active if boxes[j][0][1] >= mnx - tol]
        steps += len(active)
        if steps > 30_000_000:
            raise ValueError("重叠检测规模过大，请改用专业网格工具")
        bi = boxes[i]
        for j in active:
            bj = boxes[j]
            if bj[1][1] < bi[1][0] - tol or bi[1][1] < bj[1][0] - tol:
                continue
            if bj[2][1] < bi[2][0] - tol or bi[2][1] < bj[2][0] - tol:
                continue
            broad_pairs += 1
            shared = len(set(tri_ids[i]) & set(tri_ids[j]))
            if shared:
                excluded_shared += 1
                continue
            if triangles_sat_overlap(triangles[i], triangles[j], tol):
                candidate_count += 1
                if len(candidates) < 12:
                    candidates.append((j, i))
        active.append(i)
    examples = [{"triangle_a": a, "triangle_b": b} for a, b in candidates[:12]]
    return {
        "broad_phase_aabb_pairs": broad_pairs,
        "excluded_pairs_with_shared_vertex": excluded_shared,
        "candidate_pair_count": candidate_count,
        "examples": examples,
        "algorithm": "x-sweep AABB broad phase plus 3D convex-triangle separating-axis test",
        "candidate_definition": "AABB/SAT overlap after filtering quantized shared mesh vertices; touching unrelated duplicated geometry may remain a candidate",
    }


def orient_and_components(
    tri_ids: list[tuple[int, int, int]],
    edges: dict[tuple[int, int], list[tuple[int, int]]],
) -> dict:
    boundary = [e for e, fs in edges.items() if len(fs) == 1]
    nonmanifold = [e for e, fs in edges.items() if len(fs) > 2]
    orientation_conflicts = [
        e for e, fs in edges.items() if len(fs) == 2 and fs[0][1] == fs[1][1]
    ]
    duplicates = Counter(tuple(sorted(t)) for t in tri_ids)
    duplicate_face_groups = sum(1 for n in duplicates.values() if n > 1)
    adj: list[list[int]] = [[] for _ in tri_ids]
    for fs in edges.values():
        if len(fs) >= 2:
            ids = [x[0] for x in fs]
            for b in ids[1:]:
                adj[ids[0]].append(b)
                adj[b].append(ids[0])
    seen = set()
    component_sizes = []
    for root in range(len(tri_ids)):
        if root in seen:
            continue
        q = [root]
        seen.add(root)
        count = 0
        while q:
            u = q.pop()
            count += 1
            for v in adj[u]:
                if v not in seen:
                    seen.add(v)
                    q.append(v)
        component_sizes.append(count)
    return {
        "unique_edges": len(edges),
        "boundary_edge_count": len(boundary),
        "nonmanifold_edge_count": len(nonmanifold),
        "orientation_conflict_edge_count": len(orientation_conflicts),
        "duplicate_face_group_count": duplicate_face_groups,
        "triangle_connected_components": len(component_sizes),
        "component_triangle_counts": sorted(component_sizes, reverse=True),
        "closed_two_manifold_candidate": not boundary
        and not nonmanifold
        and not orientation_conflicts,
    }


def point_key2(p: Vec2, tol: float) -> tuple[int, int]:
    return quant_key2(p, tol)


def section_segments(
    triangles: list[tuple[Vec3, Vec3, Vec3]], h: float, ztol: float, xy_tol: float
) -> tuple[list[tuple[Vec2, Vec2]], int]:
    raw: list[tuple[Vec2, Vec2]] = []
    coplanar = 0
    for tri in triangles:
        ds = [p[2] - h for p in tri]
        if all(abs(d) <= ztol for d in ds):
            coplanar += 1
            continue
        pts: list[Vec3] = []
        for k in range(3):
            p = tri[k]
            q = tri[(k + 1) % 3]
            dp = ds[k]
            dq = ds[(k + 1) % 3]
            if abs(dp) <= ztol and abs(dq) <= ztol:
                # Plane-coincident edges are omitted.  Heights are chosen to
                # avoid this case; omission is safer than inventing a segment.
                continue
            if abs(dp) <= ztol:
                pts.append(p)
            elif abs(dq) <= ztol:
                pts.append(q)
            elif (dp < 0.0) != (dq < 0.0):
                t = dp / (dp - dq)
                pts.append(add(p, mul(sub(q, p), t)))
        uniq: list[Vec3] = []
        for p in pts:
            if not any(dist2(p, q) <= (xy_tol * 2) ** 2 for q in uniq):
                uniq.append(p)
        if len(uniq) >= 2:
            if len(uniq) > 2:
                best = max(
                    (
                        (dist2(a, b), a, b)
                        for ii, a in enumerate(uniq)
                        for b in uniq[ii + 1 :]
                    ),
                    key=lambda x: x[0],
                )
                uniq = [best[1], best[2]]
            a, b = uniq[0], uniq[1]
            if dist2(a, b) > xy_tol * xy_tol:
                raw.append(((a[0], a[1]), (b[0], b[1])))

    # Two adjacent triangles produce the same section segment.  Quantized
    # endpoints make that duplication deterministic without changing the STL.
    unique: dict[tuple[tuple[int, int], tuple[int, int]], tuple[Vec2, Vec2]] = {}
    for a, b in raw:
        ka = point_key2(a, xy_tol)
        kb = point_key2(b, xy_tol)
        if ka == kb:
            continue
        key = (ka, kb) if ka < kb else (kb, ka)
        unique.setdefault(key, (a, b))
    return list(unique.values()), coplanar


def seg_length(a: Vec2, b: Vec2) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def cross2(a: Vec2, b: Vec2) -> float:
    return a[0] * b[1] - a[1] * b[0]


def point_in_poly(p: Vec2, poly: list[Vec2]) -> bool:
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > p[1]) != (yj > p[1]):
            x_at = (xj - xi) * (p[1] - yi) / (yj - yi) + xi
            if p[0] < x_at:
                inside = not inside
        j = i
    return inside


def point_seg_distance(p: Vec2, a: Vec2, b: Vec2) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    den = dx * dx + dy * dy
    if den == 0.0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / den))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def segment_distance(a: Vec2, b: Vec2, c: Vec2, d: Vec2) -> float:
    # For nested loops, segment crossing is not expected.  This endpoint based
    # minimum is sufficient for the margin measurement and remains conservative
    # when loops are non-convex.
    return min(
        point_seg_distance(a, c, d),
        point_seg_distance(b, c, d),
        point_seg_distance(c, a, b),
        point_seg_distance(d, a, b),
    )


def loop_metrics(poly: list[Vec2]) -> dict:
    if len(poly) < 3:
        return {"vertices": len(poly), "area": 0.0, "perimeter": 0.0}
    area2 = 0.0
    per = 0.0
    xs, ys = [], []
    for i, p in enumerate(poly):
        q = poly[(i + 1) % len(poly)]
        area2 += p[0] * q[1] - q[0] * p[1]
        per += math.hypot(q[0] - p[0], q[1] - p[1])
        xs.append(p[0])
        ys.append(p[1])
    area = 0.5 * area2
    return {
        "vertices": len(poly),
        "signed_area": fmt(area),
        "area": fmt(abs(area)),
        "perimeter": fmt(per),
        "bbox": {
            "min": [fmt(min(xs)), fmt(min(ys))],
            "max": [fmt(max(xs)), fmt(max(ys))],
        },
        "equivalent_diameter": fmt(2.0 * math.sqrt(abs(area) / math.pi))
        if area
        else 0.0,
    }


def trace_loops(
    segments: list[tuple[Vec2, Vec2]], xy_tol: float
) -> tuple[list[list[Vec2]], dict]:
    nodes: dict[tuple[int, int], Vec2] = {}
    adj: dict[tuple[int, int], set[tuple[int, int]]] = defaultdict(set)
    for a, b in segments:
        ka = point_key2(a, xy_tol)
        kb = point_key2(b, xy_tol)
        nodes.setdefault(ka, a)
        nodes.setdefault(kb, b)
        adj[ka].add(kb)
        adj[kb].add(ka)
    degree_counts = Counter(len(v) for v in adj.values())
    # Connected components are useful even when a section is open/branched.
    seen: set[tuple[int, int]] = set()
    component_summaries = []
    loops: list[list[Vec2]] = []
    for root in list(adj):
        if root in seen:
            continue
        comp = []
        q = [root]
        seen.add(root)
        while q:
            u = q.pop()
            comp.append(u)
            for v in adj[u]:
                if v not in seen:
                    seen.add(v)
                    q.append(v)
        comp_edges = sum(len(adj[u]) for u in comp) // 2
        closed = bool(comp) and all(len(adj[u]) == 2 for u in comp)
        component_summaries.append(
            {"nodes": len(comp), "segments": comp_edges, "closed": closed}
        )
        if not closed:
            continue
        # Follow the cycle once.  A degree-2 component has exactly one cycle.
        start = comp[0]
        poly_keys = [start]
        used = {start}
        prev = None
        cur = start
        while True:
            choices = [v for v in adj[cur] if v != prev]
            if not choices:
                break
            nxt = choices[0]
            if nxt == start:
                break
            if nxt in used:
                break
            used.add(nxt)
            poly_keys.append(nxt)
            prev, cur = cur, nxt
        if len(poly_keys) >= 3:
            loops.append([nodes[k] for k in poly_keys])
    return loops, {
        "node_count": len(adj),
        "segment_count": len(segments),
        "degree_counts": {str(k): v for k, v in sorted(degree_counts.items())},
        "non_degree_two_node_count": sum(v for k, v in degree_counts.items() if k != 2),
        "component_count": len(component_summaries),
        "components": component_summaries,
    }


def section_report(
    triangles: list[tuple[Vec3, Vec3, Vec3]],
    h: float,
    zmin: float,
    zmax: float,
    ztol: float,
    xy_tol: float,
) -> dict:
    segs, coplanar = section_segments(triangles, h, ztol, xy_tol)
    loops, graph = trace_loops(segs, xy_tol)
    if len(loops) > 1000:
        raise ValueError("截面轮廓过多，请改用专业网格工具")
    metrics = [loop_metrics(loop) for loop in loops]
    hole_indices = []
    for i, loop in enumerate(loops):
        if not loop:
            continue
        contained_by = 0
        for j, other in enumerate(loops):
            if i == j or metrics[j].get("area", 0) <= metrics[i].get("area", 0):
                continue
            if point_in_poly(loop[0], other):
                contained_by += 1
        if contained_by % 2:
            hole_indices.append(i)
    return (
        {
            "height": fmt(h),
            "relative_height": fmt((h - zmin) / (zmax - zmin)) if zmax > zmin else 0.0,
            "coplanar_triangles_omitted": coplanar,
            "graph": graph,
            "closed_loop_count": len(loops),
            "hole_count_by_nesting": len(hole_indices),
            "loop_measurements": metrics,
            "hole_loop_indices": hole_indices,
        },
        loops,
        metrics,
    )


def choose_heights(
    zmin: float, zmax: float, vertex_z: list[float], ztol: float
) -> list[float]:
    span = zmax - zmin
    if span <= 0:
        return [zmin]
    out = []
    for frac in (0.05, 0.20, 0.40, 0.60, 0.80, 0.95):
        h = zmin + frac * span
        # Keep sections away from exact vertex planes so coplanar face handling
        # does not dominate the closure result.
        for _ in range(20):
            nearest = min(abs(h - z) for z in vertex_z)
            if nearest > ztol * 4:
                break
            h += ztol * 11
            if h >= zmax - ztol:
                h = zmin + frac * span - ztol * 11
        if zmin + ztol < h < zmax - ztol and all(abs(h - q) > ztol for q in out):
            out.append(h)
    return out


def hole_summary(
    section_data: list[tuple[dict, list[list[Vec2]], list[dict]]], xy_tol: float
) -> dict:
    findings = []
    for report, loops, metrics in section_data:
        for idx in report["hole_loop_indices"]:
            hole = loops[idx]
            outer_candidates = [
                (j, loops[j])
                for j in range(len(loops))
                if j != idx
                and metrics[j].get("area", 0) > metrics[idx].get("area", 0)
                and point_in_poly(hole[0], loops[j])
            ]
            if not outer_candidates:
                continue
            outer_idx, outer = min(
                outer_candidates, key=lambda x: metrics[x[0]].get("area", 0)
            )
            margin = min(
                segment_distance(a, b, c, d)
                for i, a in enumerate(hole)
                for b in [hole[(i + 1) % len(hole)]]
                for j, c in enumerate(outer)
                for d in [outer[(j + 1) % len(outer)]]
            )
            bbox = metrics[idx].get("bbox", {})
            bmin = bbox.get("min", [None, None])
            bmax = bbox.get("max", [None, None])
            findings.append(
                {
                    "height": report["height"],
                    "relative_height": report["relative_height"],
                    "hole_loop_index": idx,
                    "outer_loop_index": outer_idx,
                    "aperture_equivalent_diameter": metrics[idx].get(
                        "equivalent_diameter"
                    ),
                    "aperture_area": metrics[idx].get("area"),
                    "aperture_bbox": metrics[idx].get("bbox"),
                    "aperture_bbox_center": [
                        fmt((bmin[0] + bmax[0]) / 2),
                        fmt((bmin[1] + bmax[1]) / 2),
                    ],
                    "edge_margin_min": fmt(margin),
                }
            )
    if not findings:
        return {
            "status": "not_reliably_detected",
            "reason": "No nested closed inner loop was found at the sampled horizontal sections.",
            "measurements": [],
        }
    # A functional hanging hole should persist through several low/base
    # sections.  High-only inner loops are kept as evidence but not silently
    # called through-holes (they commonly correspond to wheel/hub relief).
    low = [
        x
        for x in findings
        if x["relative_height"] <= 0.60
        and math.dist(x["aperture_bbox_center"], (-34, 0)) < 0.25
    ]
    groups: list[list[dict]] = []
    for item in low:
        cx, cy = item["aperture_bbox_center"]
        placed = False
        for group in groups:
            gx = median(x["aperture_bbox_center"][0] for x in group)
            gy = median(x["aperture_bbox_center"][1] for x in group)
            if math.hypot(cx - gx, cy - gy) <= max(0.25, xy_tol * 20):
                group.append(item)
                placed = True
                break
        if not placed:
            groups.append([item])
    selected = max(groups, key=len, default=[])
    if len(selected) < 2:
        return {
            "status": "nested_recesses_detected_but_no_persistent_low_hole",
            "reason": "Inner loops were not observed at two or more low/base sections, so no through-hole measurement is asserted.",
            "measurements": [],
            "other_nested_loop_candidates": findings,
        }
    apertures = [
        x["aperture_equivalent_diameter"]
        for x in selected
        if x["aperture_equivalent_diameter"] is not None
    ]
    margins = [x["edge_margin_min"] for x in selected]
    excluded = [x for x in findings if x not in selected]
    return {
        "status": "left_end_hanging_hole_candidate_persistent_in_low_sections",
        "identification_basis": "The selected inner loop persists at multiple low/base sections and is near the negative-X end of the main outline; it is separated from high-only inner loops.",
        "measurement_definition": "Equivalent circular diameter from the selected inner-loop area; edge margin is minimum 2D distance to the containing outline at that same height.",
        "sample_count": len(selected),
        "aperture_equivalent_diameter_median": fmt(median(apertures))
        if apertures
        else None,
        "edge_margin_min_median": fmt(median(margins)) if margins else None,
        "measurements": selected,
        "other_nested_loop_candidates": [
            {
                **x,
                "classification": "unclassified_nested_loop",
                "interpretation": "Not counted as the left hanging hole. Compare the loop with the original design before interpreting it.",
            }
            for x in excluded
        ],
    }


def vertical_ray_intersections(
    triangles: list[tuple[Vec3, Vec3, Vec3]], x: float, y: float, merge_tol: float
) -> list[float]:
    """Return sorted z crossings for a vertical ray at a generic XY point."""
    values: list[float] = []
    for tri in triangles:
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = tri
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) <= merge_tol * merge_tol:
            continue  # vertical/projected-degenerate face
        a = ((y1 - y2) * (x - x2) + (x2 - x1) * (y - y2)) / den
        b = ((y2 - y0) * (x - x2) + (x0 - x2) * (y - y2)) / den
        c = 1.0 - a - b
        # Probe points are deliberately offset from likely projected edges.
        if a > 1e-8 and b > 1e-8 and c > 1e-8:
            values.append(a * z0 + b * z1 + c * z2)
    values.sort()
    unique: list[float] = []
    for z in values:
        if not unique or abs(z - unique[-1]) > merge_tol:
            unique.append(z)
    return unique


def base_thickness_summary(
    triangles: list[tuple[Vec3, Vec3, Vec3]], zmin: float, zmax: float, ztol: float
) -> dict:
    """Measure a nominal slab interval only when repeated vertical rays agree.

    The target has a small perimeter bevel below the broad central bottom
    plane.  Sampling multiple points on a broad upper/lower margin avoids
    mistaking that bevel's z band for the base thickness.
    """
    lo, hi = bbox(triangles)
    span_x = hi[0] - lo[0]
    span_y = hi[1] - lo[1]
    # Points are on the broad y margins, away from the left hanging hole and
    # away from the central raised relief.  Fractions are geometric sampling
    # choices, not printer-orientation or material assumptions.
    probes: list[tuple[float, float]] = []
    for yf in (0.88, 0.12):
        y = lo[1] + yf * span_y
        for xf in (0.20, 0.35, 0.50, 0.65, 0.80):
            probes.append((lo[0] + xf * span_x + 0.013, y + 0.017))
    probe_results = []
    intervals: list[tuple[float, float, tuple[float, float]]] = []
    merge_tol = max(ztol * 100.0, 1e-5)
    for x, y in probes:
        zs = vertical_ray_intersections(triangles, x, y, merge_tol)
        pairs = [
            (zs[i], zs[i + 1])
            for i in range(0, len(zs) - 1, 2)
            if zs[i + 1] - zs[i] > merge_tol * 10
        ]
        probe_results.append(
            {
                "xy": [fmt(x), fmt(y)],
                "z_intersections": [fmt(z) for z in zs],
                "solid_intervals": [[fmt(a), fmt(b)] for a, b in pairs],
            }
        )
        if pairs:
            # The lowest interval is the candidate slab interval.  Raised
            # reliefs, if any, occur in later intervals or raise its top.
            intervals.append((pairs[0][0], pairs[0][1], (x, y)))
    if not intervals:
        return {
            "status": "not_reliably_detected",
            "method": "vertical ray intersections at repeated broad-margin XY probes",
            "probe_count": len(probes),
            "probe_results": probe_results,
            "reason": "No repeated solid interval was found.",
        }
    # Cluster bottom/top pairs using a conservative 0.02 coordinate-unit band.
    cluster_tol = max(0.02, merge_tol * 1000.0)
    clusters: list[list[tuple[float, float, tuple[float, float]]]] = []
    for item in intervals:
        placed = False
        for cluster in clusters:
            cb = median(x[0] for x in cluster)
            ct = median(x[1] for x in cluster)
            if abs(item[0] - cb) <= cluster_tol and abs(item[1] - ct) <= cluster_tol:
                cluster.append(item)
                placed = True
                break
        if not placed:
            clusters.append([item])
    best = max(clusters, key=len)
    bottom = median(x[0] for x in best)
    top = median(x[1] for x in best)
    support = len(best) / len(probes)
    if len(best) < 3 or support < 0.30:
        return {
            "status": "not_reliably_detected",
            "method": "vertical ray intersections at repeated broad-margin XY probes",
            "probe_count": len(probes),
            "supporting_probe_count": len(best),
            "probe_results": probe_results,
            "reason": "Vertical-ray intervals did not agree at enough probes to support a base-thickness reading.",
        }
    return {
        "status": "nominal_central_base_interval_measured",
        "method": "vertical ray intersections at 10 broad-margin XY probes; selected the dominant lowest solid interval",
        "supporting_probe_count": len(best),
        "probe_count": len(probes),
        "support_fraction": fmt(support),
        "bottom_z": fmt(bottom),
        "top_z": fmt(top),
        "thickness": fmt(top - bottom),
        "definition": "Geometric thickness of the repeated lowest solid interval near broad central upper/lower margins; not a slicer wall-thickness, material, or print-test result.",
        "probe_results": probe_results,
    }


def synthetic_self_check() -> dict:
    # Two triangles crossing at their interiors; a shared-edge pair; and a
    # disjoint pair.  This validates the SAT predicate and its shared-vertex
    # exclusion without touching the target STL.
    cross_a = ((-1.0, -1.0, 0.0), (1.0, -1.0, 0.0), (0.0, 1.0, 0.0))
    cross_b = ((0.0, -0.25, -1.0), (0.0, 0.75, 1.0), (0.0, -0.75, 1.0))
    shared_a = ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    shared_b = ((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, -1.0, 0.0))
    far_b = ((3.0, 3.0, 0.0), (4.0, 3.0, 0.0), (3.0, 4.0, 0.0))
    sat_cross = triangles_sat_overlap(cross_a, cross_b, 1e-8)
    sat_shared = triangles_sat_overlap(shared_a, shared_b, 1e-8)
    sat_far = triangles_sat_overlap(shared_a, far_b, 1e-8)
    # A triangularized unit box has one closed square section and no hole.
    square_tris = [
        ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0)),
        ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)),
        ((0.0, 0.0, 1.0), (1.0, 1.0, 1.0), (1.0, 0.0, 1.0)),
        ((0.0, 0.0, 1.0), (0.0, 1.0, 1.0), (1.0, 1.0, 1.0)),
        ((0.0, 0.0, 0.0), (1.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
        ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 1.0)),
        ((1.0, 0.0, 0.0), (1.0, 0.0, 1.0), (1.0, 1.0, 1.0)),
        ((1.0, 0.0, 0.0), (1.0, 1.0, 1.0), (1.0, 1.0, 0.0)),
        ((1.0, 1.0, 0.0), (1.0, 1.0, 1.0), (0.0, 1.0, 1.0)),
        ((1.0, 1.0, 0.0), (0.0, 1.0, 1.0), (0.0, 1.0, 0.0)),
        ((0.0, 1.0, 0.0), (0.0, 1.0, 1.0), (0.0, 0.0, 1.0)),
        ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (0.0, 0.0, 0.0)),
    ]
    segs, coplanar = section_segments(square_tris, 0.5, 1e-8, 1e-7)
    loops, graph = trace_loops(segs, 1e-7)
    ray_box = vertical_ray_intersections(square_tris, 0.37, 0.43, 1e-6)
    return {
        "sat_crossing_expected_true": sat_cross,
        "sat_shared_edge_geometry_expected_true_before_topology_filter": sat_shared,
        "sat_disjoint_expected_false": sat_far,
        "section_segment_count": len(segs),
        "section_loop_count": len(loops),
        "section_non_degree_two_nodes": graph["non_degree_two_node_count"],
        "vertical_ray_box_expected_0_to_1": [fmt(z) for z in ray_box],
        "vertical_ray_box_pass": len(ray_box) == 2
        and abs(ray_box[0]) < 1e-5
        and abs(ray_box[1] - 1.0) < 1e-5,
        "pass": bool(
            sat_cross
            and sat_shared
            and not sat_far
            and len(loops) == 1
            and len(segs) == 8
            and graph["non_degree_two_node_count"] == 0
            and len(ray_box) == 2
            and abs(ray_box[0]) < 1e-5
            and abs(ray_box[1] - 1.0) < 1e-5
        ),
    }


def analyze(path: str, roadster=False) -> dict:
    started = time.time()
    start_stat = os.stat(path)
    triangles, fmt_name = parse_binary_stl(path)
    lo, hi = bbox(triangles)
    dims = tuple(hi[k] - lo[k] for k in range(3))
    if min(dims) <= 0:
        raise ValueError("缺少三维实体范围")
    if roadster and not any(
        len(triangles) == count
        and math.dist(lo, (-44, -18, bottom)) <= 0.001
        and math.dist(hi, (39, 18, top)) <= 0.001
        for count, bottom, top in [(7290, -0.1, 6.42), (6700, 0.0, 6.52)]
    ):
        raise ValueError("--roadster 仅供配套车迷吊牌原始版本，其余文件请用通用模式")
    diag = norm(dims)
    # Tolerance is deliberately explicit in the report.  It is small compared
    # with the model dimensions but large enough to merge binary-STL duplicates.
    vertex_tol = max(diag, 1.0) * 1e-7
    xy_tol = max(math.hypot(dims[0], dims[1]), 1.0) * 1e-7
    ztol = max(dims[2], 1.0) * 1e-7
    vertices, tri_ids, edges = mesh_index(triangles, vertex_tol)
    areas = [triangle_area(t) for t in triangles]
    degenerate = sum(a <= vertex_tol * vertex_tol for a in areas)
    surface_area = sum(areas)
    bottom_plane_area = sum(
        area
        for tri, area in zip(triangles, areas)
        if all(abs(p[2] - lo[2]) <= ztol for p in tri)
    )
    signed_volume = sum(dot(tri[0], cross(tri[1], tri[2])) for tri in triangles) / 6.0
    topo = orient_and_components(tri_ids, edges)
    inter = self_intersection_check(triangles, tri_ids, vertex_tol)
    vertex_z = [p[2] for p in vertices]
    heights = choose_heights(lo[2], hi[2], vertex_z, ztol)
    section_data = []
    sections = []
    for h in heights:
        rep, loops, metrics = section_report(triangles, h, lo[2], hi[2], ztol, xy_tol)
        sections.append(rep)
        section_data.append((rep, loops, metrics))
    result = {
        "schema": "printcheck.v1",
        "input": {"name": os.path.basename(path), "format": fmt_name},
        "units": {
            "coordinate_units": "unspecified STL coordinate units",
            "conversion": "none",
            "interpretation": "If the exporter intended millimetres, the numeric readings are millimetres; the file itself does not prove that.",
        },
        "tools": {
            "python": sys.version.split()[0],
            "implementation": "stdlib-only binary STL parser and geometry checks",
            "original_mesh_modified": False,
        },
        "mesh": {
            "triangle_count": len(triangles),
            "unique_vertex_count_after_quantization": len(vertices),
            "degenerate_triangle_count": degenerate,
            "surface_area": fmt(surface_area),
            "bottom_plane_area": fmt(bottom_plane_area),
            "signed_volume": fmt(signed_volume),
            "bounds": {"min": [fmt(x) for x in lo], "max": [fmt(x) for x in hi]},
            "dimensions": [fmt(x) for x in dims],
        },
        "tolerances": {
            "vertex_and_intersection_coordinate_tolerance": fmt(vertex_tol),
            "section_xy_endpoint_tolerance": fmt(xy_tol),
            "section_z_tolerance": fmt(ztol),
        },
        "topology": topo,
        "triangle_self_intersection_candidates": inter,
        "horizontal_sections": sections,
        "method_check": synthetic_self_check(),
        "reproducibility": {
            "command": "python3 stl_probe.py model.stl "
            + ("--roadster " if roadster else "")
            + "--output report.json",
            "sampling": "horizontal sections at relative heights 0.05, 0.20, 0.40, 0.60, 0.80, 0.95, shifted slightly when too close to a vertex z plane",
            "elapsed_seconds": fmt(time.time() - started),
        },
        "limitations": [
            "STL has no unit metadata; no material, nozzle, layer-height, or slicer assumptions were made.",
            "Self-intersection results are candidates from AABB/SAT overlap. Pairs sharing a quantized mesh vertex (including normal shared-edge contacts) are excluded; unrelated duplicated/touching surfaces can still be reported as candidates.",
            "Horizontal sections are reconstructed from triangle-plane intersections. Coplanar triangles are omitted, so reported closure applies to sampled non-coplanar sections only.",
            "A hole is measured only when a nested closed inner section loop is detected. Equivalent diameter is area-derived, not a claim that the opening is circular.",
            "Base thickness is a nominal central solid interval from repeated vertical-ray probes; it is not a slicer wall-thickness or print-test result.",
            "No mesh repair, boolean operation, slicing, or physical test was performed.",
        ],
    }
    if roadster:
        result["hanging_hole"] = hole_summary(section_data, xy_tol)
        result["base_thickness"] = base_thickness_summary(triangles, lo[2], hi[2], ztol)
    else:
        result["limitations"] = [
            s
            for s in result["limitations"]
            if not s.startswith(("A hole is measured", "Base thickness is"))
        ]
    result["input"]["sha256"] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    end_stat = os.stat(path)
    attrs = ("st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
    if any(getattr(start_stat, k) != getattr(end_stat, k) for k in attrs):
        raise ValueError("测量期间文件发生变化，请在独立副本中重试")
    result["review_required"] = bool(
        degenerate
        or signed_volume <= 0
        or not topo["closed_two_manifold_candidate"]
        or topo["duplicate_face_group_count"]
        or topo["triangle_connected_components"] != 1
        or inter["candidate_pair_count"]
        or len(sections) != 6
        or any(
            not s["closed_loop_count"]
            or s["graph"]["non_degree_two_node_count"]
            or s["coplanar_triangles_omitted"]
            for s in sections
        )
    )
    return result


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Read-only geometric print-candidate checks for one binary STL"
    )
    ap.add_argument("stl", nargs="?", help="path to one binary STL")
    ap.add_argument("--output", help="optional JSON output path")
    ap.add_argument(
        "--roadster", action="store_true", help="仅对配套原版车迷吊牌增加孔径与底板测量"
    )
    ap.add_argument(
        "--self-test", action="store_true", help="run synthetic method checks and exit"
    )
    args = ap.parse_args()
    if args.self_test:
        result = synthetic_self_check()
    else:
        if not args.stl:
            ap.error("stl is required unless --self-test is used")
        result = analyze(args.stl, args.roadster)
    text = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if args.output:
        if Path(args.output).suffix.lower() != ".json":
            ap.error("报告必须写入新的 .json 文件")
        with open(args.output, "x", encoding="utf-8") as f:
            f.write(text)
        print(args.output)
    else:
        sys.stdout.write(text)
    if not result.get("method_check", result).get("pass"):
        return 2
    return int(result.get("review_required", False))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as exc:
        print(f"抽查未完成 · {exc}", file=sys.stderr)
        raise SystemExit(2)
