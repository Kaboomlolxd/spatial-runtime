"""Exact binary masks on a shared integer canvas."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from enum import IntEnum
from itertools import pairwise
from typing import TypeAlias

Span: TypeAlias = tuple[int, int]
Spans: TypeAlias = tuple[Span, ...]
Box: TypeAlias = tuple[int, int, int, int]
Point: TypeAlias = tuple[int, int]


@dataclass(frozen=True)
class Band:
    top: int
    bottom: int
    ink: Spans


Mask: TypeAlias = tuple[Band, ...]


class ProximityKind(IntEnum):
    OVERLAP = 0
    EDGE = 1
    CORNER = 2
    GAP = 3


OFFSETS = {
    ProximityKind.OVERLAP: ((0, 0),),
    ProximityKind.EDGE: ((0, -1), (-1, 0), (1, 0), (0, 1)),
    ProximityKind.CORNER: ((-1, -1), (1, -1), (-1, 1), (1, 1)),
    ProximityKind.GAP: ((0, -2), (-2, 0), (2, 0), (0, 2)),
}


@dataclass(frozen=True)
class Proximity:
    kind: ProximityKind
    count: int
    example: Box
    offset: Point = (0, 0)


def union_spans(spans: Iterable[Span]) -> Spans:
    merged: list[Span] = []
    for left, right in sorted(spans):
        if merged and left <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(right, merged[-1][1])
        else:
            merged.append((left, right))
    return tuple(merged)


def subtract_spans(ink: Spans, removal: Spans) -> Spans:
    result: list[Span] = []
    first_removal = 0
    for left, right in ink:
        while first_removal < len(removal):
            start, end = removal[first_removal]
            if start >= right:
                break
            if start > left:
                result.append((left, start))
            left = max(left, end)
            if end > right:
                break
            first_removal += 1
        if left < right:
            result.append((left, right))
    return tuple(result)


def bands(runs: Iterable[tuple[int, int, Spans]]) -> Mask:
    result: list[Band] = []
    for top, bottom, ink in runs:
        if not ink:
            continue
        if result and result[-1].bottom == top and result[-1].ink == ink:
            result[-1] = Band(result[-1].top, bottom, ink)
        else:
            result.append(Band(top, bottom, ink))
    return tuple(result)


def sections(masks: Sequence[Mask]) -> Iterator[tuple[int, int, tuple[Spans, ...]]]:
    events: dict[int, list[tuple[int, Spans]]] = defaultdict(list)
    for index, mask in enumerate(masks):
        for band in mask:
            events[band.top].append((index, band.ink))
            events[band.bottom].append((index, ()))
    active: list[Spans] = [()] * len(masks)
    for start, end in pairwise(sorted(events)):
        for index, ink in events[start]:
            active[index] = ink
        yield start, end, tuple(active)


def coverage(masks: Sequence[Mask]) -> Mask:
    return bands(
        (top, bottom, union_spans(span for layer in row for span in layer))
        for top, bottom, row in sections(masks)
    )


def subtract(ink: Mask, removal: Mask) -> Mask:
    if not ink or not removal:
        return ink
    return bands(
        (top, bottom, subtract_spans(row[0], row[1]))
        for top, bottom, row in sections((ink, removal))
    )


def intersection(first: Mask, second: Mask) -> Mask:
    if not first or not second:
        return ()

    def intersect_spans(left: Spans, right: Spans) -> Iterator[Span]:
        i = j = 0
        while i < len(left) and j < len(right):
            start = max(left[i][0], right[j][0])
            end = min(left[i][1], right[j][1])
            if start < end:
                yield start, end
            left_end, right_end = left[i][1], right[j][1]
            i += left_end <= right_end
            j += right_end <= left_end

    return bands(
        (top, bottom, tuple(intersect_spans(*row)))
        for top, bottom, row in sections((first, second))
    )


def clip(mask: Mask, box: Box) -> Mask:
    left, top, right, bottom = box
    return bands(
        (
            max(top, band.top),
            min(bottom, band.bottom),
            tuple((max(left, a), min(right, b)) for a, b in band.ink if a < right and b > left),
        )
        for band in mask
        if band.top < bottom and band.bottom > top
    )


def translate(mask: Mask, dx: int, dy: int) -> Mask:
    return tuple(
        Band(band.top + dy, band.bottom + dy, tuple((a + dx, b + dx) for a, b in band.ink))
        for band in mask
    )


def rectangles(boxes: Iterable[Box]) -> Mask:
    events: dict[int, list[tuple[Span, int]]] = defaultdict(list)
    for left, top, right, bottom in boxes:
        events[top].append(((left, right), 1))
        events[bottom].append(((left, right), -1))
    active: dict[Span, int] = {}

    def sweep() -> Iterator[tuple[int, int, Spans]]:
        for top, bottom in pairwise(sorted(events)):
            for span, change in events[top]:
                count = active.get(span, 0) + change
                if count:
                    active[span] = count
                else:
                    active.pop(span, None)
            yield top, bottom, union_spans(active)

    return bands(sweep())


def transpose(mask: Mask) -> Mask:
    return rectangles(
        (band.top, left, band.bottom, right)
        for band in mask
        for left, right in band.ink
    )


def bounds(mask: Mask) -> Box | None:
    if not mask:
        return None
    return (
        min(band.ink[0][0] for band in mask),
        mask[0].top,
        max(band.ink[-1][1] for band in mask),
        mask[-1].bottom,
    )


def area(mask: Mask) -> int:
    return sum(
        (band.bottom - band.top) * sum(right - left for left, right in band.ink)
        for band in mask
    )


def proximity(first: Mask, second: Mask) -> Proximity | None:
    """Find the closest kind of contact, up to a one-pixel straight gap."""
    first_box, second_box = bounds(first), bounds(second)
    if first_box is None or second_box is None:
        return None
    ax0, ay0, ax1, ay1 = first_box
    bx0, by0, bx1, by1 = second_box
    if max(bx0 - ax1, ax0 - bx1, by0 - ay1, ay0 - by1) > 1:
        return None

    # Intersect against a shifted mask to identify exact pairs at each offset.
    # A shift and an intersection both work on spans, independent of pixel area.
    for kind in OFFSETS:
        matches = matching_offsets(first, second, kind)
        if matches:
            mask, offset = matches[0]
            band = mask[0]
            left, right = band.ink[0]
            return Proximity(
                kind, sum(area(mask) for mask, _ in matches),
                (left, band.top, right, band.bottom), offset,
            )
    return None


def matching_offsets(first: Mask, second: Mask, kind: ProximityKind) -> list[tuple[Mask, Point]]:
    return [
        (mask, (dx, dy))
        for dx, dy in OFFSETS[kind]
        if (mask := intersection(first, translate(second, -dx, -dy)))
    ]


def components(mask: Mask) -> list[Mask]:
    """Split a contact footprint into edge- or corner-connected components."""
    roots: list[int] = []
    runs: list[tuple[int, int, Span]] = []

    def root(index: int) -> int:
        while roots[index] != index:
            roots[index] = roots[roots[index]]
            index = roots[index]
        return index

    previous: Spans = ()
    prev_start = prev_bottom = 0
    for band in mask:
        current_start = len(runs)
        runs.extend((band.top, band.bottom, span) for span in band.ink)
        roots.extend(range(current_start, len(runs)))
        if prev_bottom == band.top:
            i = j = 0
            while i < len(previous) and j < len(band.ink):
                a, b = previous[i], band.ink[j]
                if max(a[0], b[0]) <= min(a[1], b[1]):
                    roots[root(current_start + j)] = root(prev_start + i)
                i += a[1] <= b[1]
                j += b[1] <= a[1]
        previous, prev_start, prev_bottom = band.ink, current_start, band.bottom

    grouped: dict[int, dict[Span, list[Span]]] = defaultdict(lambda: defaultdict(list))
    for index, (top, bottom, span) in enumerate(runs):
        grouped[root(index)][top, bottom].append(span)
    return [bands((top, bottom, tuple(spans)) for (top, bottom), spans in rows.items())
            for rows in grouped.values()]


def contact_sites(first: Mask, second: Mask, kind: ProximityKind) -> Iterator[tuple[int, Box]]:
    if not first or not second:
        return
    overlaps = intersection(first, second)
    if kind == ProximityKind.OVERLAP:
        matches = [(overlaps, (0, 0))]
    else:
        only_first, only_second = subtract(first, overlaps), subtract(second, overlaps)
        matches = matching_offsets(only_first, only_second, kind)
    occupied = coverage((first, second)) if kind == ProximityKind.GAP else ()
    sources: list[Mask] = []
    footprints: list[Mask] = []
    for mask, (dx, dy) in matches:
        if kind == ProximityKind.GAP:
            mask = subtract(mask, translate(occupied, -dx // 2, -dy // 2))
            footprints.append(translate(mask, dx // 2, dy // 2))
        sources.append(mask)
        footprints.extend((mask, translate(mask, dx, dy)))
    for component in components(coverage(footprints)):
        box = bounds(component)
        assert box is not None
        yield sum(area(intersection(component, source)) for source in sources), box


def contours(mask: Mask) -> Iterator[tuple[Point, ...]]:
    """Follow pixel edges clockwise around ink, keeping corner-touching islands separate."""
    edges: dict[Point, set[Point]] = defaultdict(set)

    def edge(start: Point, end: Point) -> None:
        edges[start].add(end)

    def boundary(y: int, above: Spans, below: Spans) -> None:
        for left, right in subtract_spans(below, above):
            edge((left, y), (right, y))
        for left, right in subtract_spans(above, below):
            edge((right, y), (left, y))

    previous = Band(0, 0, ())
    for band in mask:
        if previous.bottom != band.top:
            boundary(previous.bottom, previous.ink, ())
            boundary(band.top, (), band.ink)
        else:
            boundary(band.top, previous.ink, band.ink)
        for left, right in band.ink:
            edge((left, band.bottom), (left, band.top))
            edge((right, band.top), (right, band.bottom))
        previous = band
    boundary(previous.bottom, previous.ink, ())

    def direction(start: Point, end: Point) -> int:
        if end[0] != start[0]:
            return 0 if end[0] > start[0] else 2
        return 1 if end[1] > start[1] else 3

    def take(start: Point, end: Point) -> None:
        edges[start].remove(end)
        if not edges[start]:
            del edges[start]

    starts = sorted(edges, key=lambda point: (point[1], point[0]))
    for start in starts:
        while start in edges:
            first = min(edges[start])
            take(start, first)
            path = [start]
            previous_point, current = start, first
            while current != start:
                incoming = direction(previous_point, current)
                for turn in (1, 0, 3, 2):
                    next_point = next(
                        (end for end in edges[current] if direction(current, end) == (incoming + turn) % 4),
                        None,
                    )
                    if next_point is not None:
                        break
                assert next_point is not None
                take(current, next_point)
                if direction(current, next_point) != incoming:
                    path.append(current)
                previous_point, current = current, next_point
            if direction(previous_point, start) == direction(start, first):
                path.pop(0)
            yield (*path, path[0])
