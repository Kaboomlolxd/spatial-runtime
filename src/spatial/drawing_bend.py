"""Replace a traced edge with a local quadratic or cubic draft."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from fractions import Fraction
from itertools import pairwise
from math import ceil, comb

from . import scanlines as scan
from .scanlines import Box, Mask, Point, Spans

GRID = 256


def bend(
    mask: Mask, path_index: int, start: int, stop: int, box: Box, controls: tuple[Point, ...],
    stroke: int = 0,
) -> tuple[Mask, Mask]:
    paths = list(scan.contours(mask))
    if not 1 <= path_index <= len(paths):
        raise ValueError(f"No outline {path_index} on this layer and paint")
    path = paths[path_index - 1][:-1]
    size = len(path)
    if not (0 <= start < size and 0 <= stop < size and start != stop):
        raise ValueError(f"Use two distinct vertex indices within [0,{size})")
    edge_indices = tuple((start + n) % size for n in range((stop - start) % size))
    old_edge = tuple(path[i] for i in (*edge_indices, stop))
    control_polygon = (old_edge[0], *controls, old_edge[-1])
    x0, y0, x1, y1 = box
    if any(not (x0 <= x <= x1 and y0 <= y <= y1) for x, y in (*old_edge, *controls)):
        raise ValueError("Selected edge and control points must fit inside the bend box")

    a, b = old_edge[0], old_edge[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    projections = [(x - a[0]) * dx + (y - a[1]) * dy for x, y in control_polygon]
    if (dx, dy) == (0, 0) or projections != sorted(projections):
        raise ValueError("Control points must progress from the first endpoint toward the last")

    curve = sample_curve(control_polygon)
    curve_edges = list(pairwise(curve))
    wedge = tuple((x * GRID, y * GRID) for x, y in old_edge) + curve[-2::-1]
    selected = set(edge_indices)
    for index, other in enumerate(paths, start=1):
        for i, (p, q) in enumerate(pairwise(other)):
            if index == path_index and i in selected:
                continue
            if max(p[0], q[0]) < x0 or min(p[0], q[0]) > x1 or max(p[1], q[1]) < y0 or min(p[1], q[1]) > y1:
                continue
            c, d = (p[0] * GRID, p[1] * GRID), (q[0] * GRID, q[1] * GRID)
            midpoint = ((c[0] + d[0]) // 2, (c[1] + d[1]) // 2)
            if inside_polygon(midpoint, wedge) or any(
                crosses_boundary(first, last, c, d, (curve[0], curve[-1])) for first, last in curve_edges
            ):
                raise ValueError("New curve would change an unselected edge of this paint")
    delta = fill_polygon(wedge)
    reshaped = scan.coverage((scan.subtract(mask, delta), scan.subtract(delta, mask)))
    outline = scan.intersection(reshaped, stroke_curve(curve, stroke, box)) if stroke and delta else ()
    return reshaped, outline


def sample_curve(points: tuple[Point, ...]) -> tuple[Point, ...]:
    degree = len(points) - 1
    steps = max(1, 2 * sum(max(abs(u - x), abs(v - y)) for (x, y), (u, v) in pairwise(points)))
    divisor = steps ** degree
    result: list[Point] = []
    for step in range(steps + 1):
        weights = [comb(degree, j) * step ** j * (steps - step) ** (degree - j)
                   for j in range(degree + 1)]
        x = (GRID * sum(weight * p[0] for weight, p in zip(weights, points, strict=True)) + divisor // 2) // divisor
        y = (GRID * sum(weight * p[1] for weight, p in zip(weights, points, strict=True)) + divisor // 2) // divisor
        if not result or result[-1] != (x, y):
            result.append((x, y))
    return tuple(result)


def crosses_boundary(a: Point, b: Point, c: Point, d: Point, anchors: tuple[Point, Point]) -> bool:
    left = max(min(a[0], b[0]), min(c[0], d[0]))
    right = min(max(a[0], b[0]), max(c[0], d[0]))
    top = max(min(a[1], b[1]), min(c[1], d[1]))
    bottom = min(max(a[1], b[1]), max(c[1], d[1]))
    if left > right or top > bottom:
        return False

    def side(p: Point, q: Point, r: Point) -> int:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    s, t = side(a, b, c), side(a, b, d)
    u, v = side(c, d, a), side(c, d, b)
    if s * t > 0 or u * v > 0:
        return False
    touches_anchor = any(p in (a, b) and p in (c, d) for p in anchors)
    return not touches_anchor or (s == t == 0 and (left < right or top < bottom))


def inside_polygon(point: Point, path: tuple[Point, ...]) -> bool:
    x, y = point
    crossings = 0
    for (x0, y0), (x1, y1) in pairwise(path):
        if y0 <= y < y1 and (x - x0) * (y1 - y0) < (x1 - x0) * (y - y0):
            crossings += 1
        elif y1 <= y < y0 and (x - x1) * (y0 - y1) < (x0 - x1) * (y - y1):
            crossings += 1
    return crossings % 2 == 1


def fill_polygon(path: tuple[Point, ...]) -> Mask:
    """Scan-convert a closed fixed-point path with an even-odd pixel-center rule."""
    crossings: dict[int, list[Fraction]] = defaultdict(list)
    for a, b in pairwise(path):
        (x0, y0), (x1, y1) = sorted((a, b), key=lambda point: point[1])
        first = ceil(Fraction(y0, GRID) - Fraction(1, 2))
        stop = ceil(Fraction(y1, GRID) - Fraction(1, 2))
        for y in range(first, stop):
            center = y * GRID + GRID // 2
            x = x0 + Fraction((x1 - x0) * (center - y0), y1 - y0)
            crossings[y].append(x / GRID - Fraction(1, 2))

    def rows() -> Iterator[tuple[int, int, Spans]]:
        for y, row in sorted(crossings.items()):
            edges = iter(sorted(row))
            yield y, y + 1, scan.union_spans(
                (left, right) for a, b in zip(edges, edges, strict=True)
                if (left := ceil(a)) < (right := ceil(b))
            )

    return scan.bands(rows())


def stroke_curve(curve: tuple[Point, ...], width: int, box: Box) -> Mask:
    """Mark pixels within width of the curve, clipped to the selected box."""
    bx0, by0, bx1, by1 = box
    radius = width * GRID
    squared = radius * radius
    pixels: dict[int, set[int]] = defaultdict(set)
    for (x0, y0), (x1, y1) in pairwise(curve):
        dx, dy = x1 - x0, y1 - y0
        length = dx * dx + dy * dy
        left = max(bx0, (min(x0, x1) - radius) // GRID)
        right = min(bx1, (max(x0, x1) + radius) // GRID + 1)
        top = max(by0, (min(y0, y1) - radius) // GRID)
        bottom = min(by1, (max(y0, y1) + radius) // GRID + 1)
        for y in range(top, bottom):
            v = y * GRID + GRID // 2 - y0
            for x in range(left, right):
                u = x * GRID + GRID // 2 - x0
                dot = u * dx + v * dy
                if dot <= 0:
                    near = u * u + v * v <= squared
                elif dot >= length:
                    near = (u - dx) ** 2 + (v - dy) ** 2 <= squared
                else:
                    near = (u * dy - v * dx) ** 2 <= length * squared
                if near:
                    pixels[y].add(x)
    return scan.bands((y, y + 1, scan.union_spans((x, x + 1) for x in row))
                      for y, row in sorted(pixels.items()))
