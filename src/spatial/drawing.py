"""A text document for layered, black-and-white drawings."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from itertools import combinations, pairwise

from . import scanlines as scan
from .drawing_bend import bend
from .raster import RasterImage
from .scanlines import Band, Box, Mask, Span, Spans

NAME = r"[A-Za-z][A-Za-z0-9_.-]*"
X = r"x\[(\d+),(\d+)\)"
Y = r"y\[(\d+),(\d+)\)"
ROW = re.compile(rf"{Y}\s+({X}(?:\s+{X})*)")


@dataclass(frozen=True)
class Mark:
    name: str
    x: int
    y: int
    note: str


@dataclass
class Layer:
    ink: Mask = ()
    comments: list[str] = field(default_factory=list)
    notes: list[tuple[Span, str]] = field(default_factory=list)
    marks: dict[str, Mark] = field(default_factory=dict)
    white: Mask = ()

    def paint(self) -> Mask:
        return scan.coverage((self.ink, self.white)) if self.white else self.ink


@dataclass
class Drawing:
    width: int
    height: int
    layers: dict[str, Layer] = field(default_factory=dict)
    comments: list[str] = field(default_factory=list)

    @property
    def canvas(self) -> Box:
        return 0, 0, self.width, self.height

    def layer(self, name: str) -> Layer:
        if name not in self.layers:
            raise ValueError(f"Unknown layer: {name}")
        return self.layers[name]

    def mask(self, layer: str | None = None) -> Mask:
        if layer is not None:
            return self.layer(layer).ink
        if not any(item.white for item in self.layers.values()):
            return scan.coverage([item.ink for item in self.layers.values()])
        return scan.coverage(list(self.visible_ink().values()))

    def visible_ink(self) -> dict[str, Mask]:
        visible: dict[str, Mask] = {}
        above: Mask = ()
        for name, layer in reversed(self.layers.items()):
            visible[name] = scan.subtract(layer.ink, above)
            above = scan.coverage((above, layer.paint()))
        return visible

    def check_box(self, box: Box) -> None:
        x0, y0, x1, y1 = box
        if not (0 <= x0 < x1 <= self.width and 0 <= y0 < y1 <= self.height):
            raise ValueError(f"{box_text(box)} must be a nonempty region within the canvas")

    def overview(self, step: int | None = None, *, layer: str | None = None) -> str:
        if layer is not None:
            self.layer(layer)
        lines = [f"canvas {self.width} {self.height} | x right, y down | layers bottom to top"]
        lines.extend(f"# {note}" for note in self.comments)
        for name, item in self.layers.items():
            if layer is not None and name != layer:
                continue
            lines.append(f"layer {name} | {box_text(scan.bounds(item.paint()))}")
            lines.extend(f"  # {note}" for note in item.comments)
            for mark in item.marks.values():
                lines.append(f"  {mark.name} ({mark.x},{mark.y}){comment(mark.note)}")
        lines.extend(
            proximity_lines(self, layer=layer) or ["No nearby layer pairs."]
        )
        if step is not None:
            if step <= 0:
                raise ValueError("Overview step must be positive")
            coarse = scan.rectangles(
                (
                    (left // step) * step,
                    (band.top // step) * step,
                    min(self.width, ((right + step - 1) // step) * step),
                    min(self.height, ((band.bottom + step - 1) // step) * step),
                )
                for band in self.mask()
                for left, right in band.ink
            )
            lines.append(f"composite overview | {step}-pixel blocks | any ink marks a block")
            lines.extend(format_band(band) for band in coarse)
            if not coarse:
                lines.append("empty")
        return "\n".join(lines)

    def compare(self, first: str, second: str, *rest: str) -> str:
        points = [(name, self.find_mark(name)) for name in (first, second, *rest)]
        lines = [
            f"{left} ({a.x},{a.y}) -> {right} ({b.x},{b.y}) | {describe_offset(a, b)}"
            for (left, a), (right, b) in pairwise(points)
        ]
        if rest:
            start, end = points[0][1], points[-1][1]
            lines.append(f"{first} -> {points[-1][0]} overall | {describe_offset(start, end)}")
        return "\n".join(lines)

    def find_mark(self, target: str) -> Mark:
        for name, layer in self.layers.items():
            for mark in layer.marks.values():
                if f"{name}:{mark.name}" == target:
                    return mark
        matches = [layer.marks[target] for layer in self.layers.values() if target in layer.marks]
        if len(matches) == 1:
            return matches[0]
        if matches:
            raise ValueError(f"Ambiguous mark: {target}. Use layer:mark")
        raise ValueError(f"Unknown mark: {target}")

    def read(self, box: Box, *, layer: str | None, vertical: bool, stack: bool) -> str:
        self.check_box(box)
        item = self.layer(layer) if layer is not None else None
        if stack:
            masks = [(name, paint) for key, entry in self.layers.items()
                     for name, paint in ((key, entry.ink), (f"{key}:white", entry.white)) if paint]
        elif item is not None:
            masks = [("", item.ink), ("=white", item.white)]
        else:
            masks = [("", self.mask())]
        masks = [(name, scan.clip(mask, box)) for name, mask in masks]
        x0, y0, x1, y1 = box
        if vertical:
            masks = [(name, scan.transpose(mask)) for name, mask in masks]
            x0, y0, x1, y1 = y0, x0, y1, x1
        lane, axis = ("x", "y") if vertical else ("y", "x")
        view = layer or "composite"
        if stack:
            view = "stack"
            if layer is not None:
                view = f"stack on {layer} {'paint' if item and item.white else 'ink'}"
        order = " | top > bottom" if stack else ""
        lines = [f"{view} | {box_text(box)} | {lane} bands{order}"]
        if layer is not None:
            for (top, bottom), text in self.layer(layer).notes:
                if top < box[3] and bottom > box[1]:
                    lines.append(f"# y[{top},{bottom}) {text}")
        # A sentinel bounds the sweep, including empty lanes before and after the ink.
        sentinel = (Band(y0, y1, ((x0, x1),)),)
        names = [name for name, _ in masks]
        previous: tuple[int, int, str] | None = None
        for start, end, rows in scan.sections([*(mask for _, mask in masks), sentinel]):
            if stack:
                text = "  ".join(
                    f"{axis}[{left},{right})={'>'.join(labels) or '.'}"
                    for left, right, labels in stack_spans(rows[:-1], names, x0, x1)
                    if layer is None or layer in labels or f"{layer}:white" in labels
                ) or (f"no {layer} {'paint' if item and item.white else 'ink'}" if layer is not None else "empty")
            else:
                spans = sorted((left, right, label) for label, row in zip(names, rows[:-1], strict=True)
                               for left, right in row)
                text = "  ".join(f"{axis}[{left},{right}){label}" for left, right, label in spans) or "empty"
            if previous is not None and previous[2] == text:
                previous = previous[0], end, text
            else:
                if previous is not None:
                    lines.append(f"{lane}[{previous[0]},{previous[1]})  {previous[2]}")
                previous = start, end, text
        if previous is not None:
            lines.append(f"{lane}[{previous[0]},{previous[1]})  {previous[2]}")
        return "\n".join(lines)

    def to_text(self) -> str:
        lines = [f"canvas {self.width} {self.height}"]
        lines.extend(f"# {note}" for note in self.comments)
        for name, layer in self.layers.items():
            lines.extend(("", f"layer {name}"))
            lines.extend(f"# {note}" for note in layer.comments)
            lines.extend(
                f"mark {mark.name} {mark.x} {mark.y}{comment(mark.note)}"
                for mark in layer.marks.values()
            )
            lines.extend(f"note y[{top},{bottom}) # {text}" for (top, bottom), text in layer.notes)
            lines.extend(format_band(band) for band in layer.ink)
            lines.extend(f"white {format_band(band)}" for band in layer.white)
        return "\n".join(lines) + "\n"

    def render(self, scale: int) -> RasterImage:
        if scale <= 0:
            raise ValueError("Render scale must be positive")
        width, height = self.width * scale, self.height * scale
        image = RasterImage(width, height, bytearray(b"\xff") * (width * height * 4))
        for band in self.mask():
            for left, right in band.ink:
                black = b"\0\0\0\xff" * ((right - left) * scale)
                for y in range(band.top * scale, band.bottom * scale):
                    start = (y * width + left * scale) * 4
                    image.pixels[start : start + len(black)] = black
        return image


def comment(text: str) -> str:
    return f" # {text}" if text else ""


def describe_offset(a: Mark, b: Mark) -> str:
    dx, dy = b.x - a.x, b.y - a.y
    horizontal = f"{abs(dx)} px {'right' if dx > 0 else 'left'}" if dx else "same x"
    vertical = f"{abs(dy)} px {'down' if dy > 0 else 'up'}" if dy else "same y"
    return f"{horizontal}, {vertical}"


def box_text(box: Box | None) -> str:
    if box is None:
        return "empty"
    x0, y0, x1, y1 = box
    return f"x[{x0},{x1}) y[{y0},{y1})"


def format_band(band: Band) -> str:
    ink = " ".join(f"x[{left},{right})" for left, right in band.ink)
    return f"y[{band.top},{band.bottom})  {ink}"


def describe_proximity(relation: scan.Proximity | None) -> str:
    if relation is None:
        return "no nearby ink"
    x0, y0, x1, y1 = relation.example
    dx, dy = relation.offset
    if relation.kind == scan.ProximityKind.OVERLAP:
        location = box_text(relation.example)
        total_here = (x1 - x0) * (y1 - y0)
        label = f"{relation.count} overlapping px"
    elif relation.kind == scan.ProximityKind.EDGE:
        location = f"x[{x0},{x1}) at y={y0 + (dy > 0)}" if dy else f"y[{y0},{y1}) at x={x0 + (dx > 0)}"
        total_here = x1 - x0 if dy else y1 - y0
        label = f"{relation.count} shared {'edge' if relation.count == 1 else 'edges'}"
    else:
        label = "corner contact" if relation.kind == scan.ProximityKind.CORNER else "1 px straight gap"
        return f"{label} between ({x0},{y0}) and ({x0 + dx},{y0 + dy})"
    return f"{label}, {'along' if total_here == relation.count else 'e.g.'} {location}"


def proximity_lines(
    drawing: Drawing, *, layer: str | None = None, before: Drawing | None = None
) -> list[str]:
    pairs: list[tuple[scan.ProximityKind, str]] = []
    for first, second in combinations(reversed(drawing.layers), 2):
        if layer is not None and layer not in (first, second):
            continue
        a, b = drawing.mask(first), drawing.mask(second)
        previous = None
        if before is not None:
            old_a, old_b = before.mask(first), before.mask(second)
            if (a, b) == (old_a, old_b):
                continue
            previous = scan.proximity(old_a, old_b)
        current = scan.proximity(a, b)
        nearest = current or previous
        if nearest is None:
            continue
        kind = nearest.kind
        description = describe_proximity(current)
        if before is not None:
            old_description = describe_proximity(previous)
            if old_description == description:
                continue
            if previous is not None:
                kind = min(kind, previous.kind)
            description = f"{old_description} -> {description}"
        pairs.append((kind, f"{first} / {second} | {description}"))
    if not pairs:
        return []
    pairs.sort(key=lambda pair: pair[0])
    limit = 8 if layer is None else len(pairs)
    lines = ["Changed layer relationships" if before is not None else "Nearby layer pairs"]
    lines.extend(line for _, line in pairs[:limit])
    if len(pairs) > limit:
        lines.append(f"+{len(pairs) - limit} more pairs | use overview --layer NAME to focus")
    return lines


def parse_band(drawing: Drawing, text: str) -> Band:
    match = ROW.fullmatch(text)
    if not match:
        raise ValueError("Expected y[top,bottom) followed by one or more x[left,right) spans")
    top, bottom = int(match[1]), int(match[2])
    spans = tuple((int(left), int(right)) for left, right in re.findall(X, match[3]))
    for left, right in spans:
        drawing.check_box((left, top, right, bottom))
    return Band(top, bottom, scan.union_spans(spans))


def parse_box(drawing: Drawing, text: str) -> Box:
    match = re.fullmatch(rf"{X}\s+{Y}", text)
    if not match:
        raise ValueError("Expected a crop in the form x[left,right) y[top,bottom)")
    left, right, top, bottom = map(int, match.groups())
    box = left, top, right, bottom
    drawing.check_box(box)
    return box


def parse(text: str) -> Drawing:
    drawing: Drawing | None = None
    layer: Layer | None = None
    pending: list[tuple[Band, int]] = []
    pending_white: list[tuple[Band, int]] = []

    def normalize(source: list[tuple[Band, int]]) -> Mask:
        ordered = sorted(source, key=lambda item: item[0].top)
        for (previous, _), (band, line) in pairwise(ordered):
            if previous.bottom > band.top:
                raise ValueError(f"Line {line}: y bands of the same paint overlap")
        return scan.bands((band.top, band.bottom, band.ink) for band, _ in ordered)

    def finish(current: Layer | None) -> None:
        if current is None:
            return
        current.ink = normalize(pending)
        current.white = normalize(pending_white)
        overlap = scan.bounds(scan.intersection(current.ink, current.white))
        if overlap is not None:
            raise ValueError(f"Black and white paint overlap at {box_text(overlap)}")
        pending.clear()
        pending_white.clear()

    for index, raw in enumerate(text.splitlines(), start=1):
        body, _, note = raw.partition("#")
        body, note = body.strip(), note.strip()
        try:
            if not body:
                if note:
                    if layer is not None:
                        layer.comments.append(note)
                    elif drawing is not None:
                        drawing.comments.append(note)
                    else:
                        raise ValueError("Put comments after the canvas declaration")
                continue
            if drawing is None:
                dimensions = re.fullmatch(r"canvas\s+(\d+)\s+(\d+)", body)
                if not dimensions or not all(int(value) > 0 for value in dimensions.groups()):
                    raise ValueError("Start with canvas WIDTH HEIGHT using positive integers")
                drawing = Drawing(int(dimensions[1]), int(dimensions[2]))
                if note:
                    drawing.comments.append(note)
                continue
            header = re.fullmatch(rf"layer\s+({NAME})", body)
            if header:
                finish(layer)
                if header[1] in drawing.layers:
                    raise ValueError(f"Duplicate layer: {header[1]}")
                layer = drawing.layers[header[1]] = Layer()
                if note:
                    layer.comments.append(note)
                continue
            if layer is None:
                raise ValueError("Declare a layer before its content")
            mark = re.fullmatch(rf"mark\s+({NAME})\s+(\d+)\s+(\d+)", body)
            row_note = re.fullmatch(rf"note\s+{Y}", body)
            if mark:
                x, y = int(mark[2]), int(mark[3])
                drawing.check_box((x, y, x + 1, y + 1))
                if mark[1] in layer.marks:
                    raise ValueError(f"Duplicate mark: {mark[1]}")
                layer.marks[mark[1]] = Mark(mark[1], x, y, note)
            elif row_note:
                top, bottom = int(row_note[1]), int(row_note[2])
                drawing.check_box((0, top, drawing.width, bottom))
                if not note:
                    raise ValueError("A row note needs text after #")
                layer.notes.append(((top, bottom), note))
            else:
                is_white = body.split(maxsplit=1)[0] == "white"
                band = parse_band(drawing, body[5:].strip() if is_white else body)
                (pending_white if is_white else pending).append((band, index))
                if note:
                    layer.notes.append(((band.top, band.bottom), note))
        except ValueError as error:
            raise ValueError(f"Line {index}: {error}") from error
    if drawing is None:
        raise ValueError("Missing canvas declaration")
    finish(layer)
    return drawing


def stack_spans(
    rows: tuple[Spans, ...], names: list[str], left: int, right: int
) -> Iterator[tuple[int, int, tuple[str, ...]]]:
    events: dict[int, list[tuple[int, bool]]] = defaultdict(list)
    events[left], events[right] = [], []
    for index, row in enumerate(rows):
        for start, end in row:
            events[start].append((index, True))
            events[end].append((index, False))
    active: set[int] = set()
    for start, end in pairwise(sorted(events)):
        for index, entering in events[start]:
            if entering:
                active.add(index)
            else:
                active.remove(index)
        yield start, end, tuple(names[index] for index in sorted(active, reverse=True))


def apply_edits(drawing: Drawing, patch: str) -> tuple[Drawing, str]:
    edited = Drawing(
        drawing.width,
        drawing.height,
        {name: replace(layer, marks=dict(layer.marks)) for name, layer in drawing.layers.items()},
        drawing.comments,
    )
    for index, raw in enumerate(patch.splitlines(), start=1):
        body = raw.partition("#")[0].strip()
        if not body:
            continue
        fields = body.split(maxsplit=2)
        try:
            if len(fields) != 3:
                raise ValueError("Expected add, white, erase, move, bend, or mark, followed by a layer and arguments")
            operation, name, arguments = fields
            layer = edited.layer(name)
            if operation in ("add", "white", "erase"):
                paint = (parse_band(edited, arguments),)
                layer.ink = scan.coverage((layer.ink, paint)) if operation == "add" else scan.subtract(layer.ink, paint)
                layer.white = scan.coverage((layer.white, paint)) if operation == "white" else scan.subtract(layer.white, paint)
            elif operation == "move":
                shift = re.fullmatch(r"(-?\d+)\s+(-?\d+)(?:\s+(.+))?", arguments)
                if not shift:
                    raise ValueError("Expected move LAYER DX DY, optionally with a crop or with-annotations")
                dx, dy = int(shift[1]), int(shift[2])
                option = shift[3]
                ink, white = layer.ink, layer.white
                if option and option != "with-annotations":
                    box = parse_box(edited, option)
                    ink, white = scan.clip(ink, box), scan.clip(white, box)
                moved_ink, moved_white = scan.translate(ink, dx, dy), scan.translate(white, dx, dy)
                for moved in (moved_ink, moved_white):
                    if (moved_bounds := scan.bounds(moved)) is not None:
                        edited.check_box(moved_bounds)
                if option == "with-annotations":
                    move_annotations(edited, layer, dx, dy)
                layer.ink = scan.coverage((scan.subtract(scan.subtract(layer.ink, ink), moved_white), moved_ink))
                layer.white = scan.coverage((scan.subtract(scan.subtract(layer.white, white), moved_ink), moved_white))
            elif operation == "bend":
                curve = re.fullmatch(
                    rf"(black|white|paint)\s+(\d+)\s+(\d+)\s+(\d+)\s+({X}\s+{Y})"
                    r"\s+via\s+(\d+\s+\d+(?:\s+\d+\s+\d+)?)(?:\s+stroke\s+(\d+))?",
                    arguments,
                )
                if not curve:
                    raise ValueError("Expected bend LAYER black|white|paint OUTLINE START STOP x[left,right) y[top,bottom) via X Y [X Y]")
                color, path, start, stop, crop = curve.group(1, 2, 3, 4, 5)
                coords = iter(map(int, curve[10].split()))
                controls = tuple(zip(coords, coords, strict=True))
                box = parse_box(edited, crop)
                stroke = int(curve[11]) if curve[11] is not None else 0
                if curve[11] is not None and (color != "paint" or stroke < 1):
                    raise ValueError("A positive stroke is available only for a paint bend")
                original = {"black": layer.ink, "white": layer.white, "paint": layer.paint()}[color]
                reshaped, new_stroke = bend(original, int(path), int(start), int(stop), box, controls, stroke)
                if color == "black":
                    layer.ink, layer.white = reshaped, scan.subtract(layer.white, reshaped)
                elif color == "white":
                    layer.white, layer.ink = reshaped, scan.subtract(layer.ink, reshaped)
                else:
                    layer.ink = scan.coverage((scan.intersection(layer.ink, reshaped), new_stroke))
                    layer.white = scan.subtract(reshaped, layer.ink)
            elif operation == "mark":
                mark = re.fullmatch(rf"({NAME})\s+(\d+)\s+(\d+)", arguments)
                if not mark:
                    raise ValueError("Expected mark LAYER NAME X Y")
                x, y = int(mark[2]), int(mark[3])
                edited.check_box((x, y, x + 1, y + 1))
                previous = layer.marks.get(mark[1])
                note = raw.partition("#")[2].strip() if "#" in raw else previous.note if previous else ""
                layer.marks[mark[1]] = Mark(mark[1], x, y, note)
            else:
                raise ValueError(f"Unknown edit: {operation}")
        except ValueError as error:
            raise ValueError(f"Edit line {index}: {error}") from error
    return edited, describe_edit(drawing, edited)


def move_annotations(drawing: Drawing, layer: Layer, dx: int, dy: int) -> None:
    marks = {name: replace(mark, x=mark.x + dx, y=mark.y + dy) for name, mark in layer.marks.items()}
    notes = [((top + dy, bottom + dy), text) for (top, bottom), text in layer.notes]
    for mark in marks.values():
        drawing.check_box((mark.x, mark.y, mark.x + 1, mark.y + 1))
    for (top, bottom), _ in notes:
        drawing.check_box((0, top, drawing.width, bottom))
    layer.marks = marks
    layer.notes = notes


def describe_edit(before: Drawing, after: Drawing) -> str:
    changed: list[Mask] = []
    changes: list[str] = []
    names = list(before.layers)
    above: Mask = ()
    paint_label = "paint" if any(layer.white for layer in after.layers.values()) else "ink"
    for index in reversed(range(len(names))):
        name = names[index]
        old, new = before.layers[name].ink, after.layers[name].ink
        if old != new:
            added, removed = scan.subtract(new, old), scan.subtract(old, new)
            changed.extend((added, removed))
            added_area = scan.area(added)
            hidden = added_area - scan.area(scan.subtract(added, above))
            below = scan.coverage([after.layers[lower].ink for lower in names[:index]])
            covers = added_area - scan.area(scan.subtract(added, below))
            details = []
            if hidden:
                details.append(f"{hidden} added under other {paint_label}")
            if covers:
                details.append(f"{covers} added over other ink")
            cover = f" ({', '.join(details)})" if details else ""
            changes.append(f"{name} +{added_area} -{scan.area(removed)} px{cover}")
        old_white, new_white = before.layers[name].white, after.layers[name].white
        if old_white != new_white:
            added, removed = scan.subtract(new_white, old_white), scan.subtract(old_white, new_white)
            changed.extend((added, removed))
            changes.append(f"{name} white +{scan.area(added)} -{scan.area(removed)} px")
        old_marks, new_marks = before.layers[name].marks, after.layers[name].marks
        for mark in new_marks.values():
            previous = old_marks.get(mark.name)
            if previous != mark:
                origin = f" from ({previous.x},{previous.y})" if previous is not None else ""
                changes.append(f"{name}:{mark.name} -> ({mark.x},{mark.y}){origin}")
        if before.layers[name].notes != after.layers[name].notes:
            count = len(after.layers[name].notes)
            changes.append(f"{name} moved {count} row {'note' if count == 1 else 'notes'}")
        above = scan.coverage((above, after.layers[name].paint()))
    box = scan.bounds(scan.coverage(changed))
    if box is None:
        return " | ".join([*changes, "no ink changed"]) if changes else "No changes."
    old_visible, new_visible = before.visible_ink(), after.visible_ink()
    old, new = scan.coverage(list(old_visible.values())), scan.coverage(list(new_visible.values()))
    added_area, removed_area = scan.area(scan.subtract(new, old)), scan.area(scan.subtract(old, new))
    summary = " | ".join([*changes, f"composite +{added_area} -{removed_area} px", box_text(box)])
    exposures = []
    for name in names:
        retained = scan.intersection(before.layers[name].ink, after.layers[name].ink)
        if old_visible[name] == new_visible[name] or not retained:
            continue
        revealed = scan.intersection(retained, scan.subtract(new_visible[name], old_visible[name]))
        covered = scan.intersection(retained, scan.subtract(old_visible[name], new_visible[name]))
        for label, mask in (("revealed", revealed), ("covered", covered)):
            if mask:
                exposures.append(f"{name} | {scan.area(mask)} ink px {label} | {box_text(scan.bounds(mask))}")
    if len(exposures) > 8:
        exposures = [*exposures[:8], f"+{len(exposures) - 8} more visibility changes | use edit --changes"]
    return "\n".join([summary, *exposures, *proximity_lines(after, before=before)])


def exact_changes(before: Drawing, after: Drawing, box: Box) -> Iterator[str]:
    before.check_box(box)
    old_visible, new_visible = before.visible_ink(), after.visible_ink()

    def diff(old: Mask, new: Mask) -> tuple[Mask, Mask]:
        if old == new:
            return (), ()
        old, new = scan.clip(old, box), scan.clip(new, box)
        return scan.subtract(old, new), scan.subtract(new, old)

    for name, old in before.layers.items():
        new = after.layers[name]
        black = diff(old.ink, new.ink)
        visible = diff(old_visible[name], new_visible[name])
        for label, change in (
            ("black (visible)", black) if black == visible else ("black", black),
            ("white", diff(old.white, new.white)),
            ("visible black", visible if black != visible else ((), ())),
        ):
            for sign, mask in zip(("-", "+"), change, strict=True):
                yield from (f"{name} {label} {sign} {format_band(band)}" for band in mask)
