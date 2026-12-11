from __future__ import annotations

import argparse
import sys
from itertools import groupby, pairwise
from pathlib import Path

from . import scanlines as scan
from .drawing import Drawing, apply_edits, box_text, exact_changes, parse
from .runner import _atomic_write_if_changed


def add_drawing_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser("draw", help="Read and edit a layered span drawing")
    parser.add_argument("source", type=Path, help="Text drawing (.spans)")
    actions = parser.add_subparsers(dest="action", required=True)

    overview = actions.add_parser("overview", help="Show layer bounds, landmarks, and nearby ink")
    overview.add_argument("--step", type=int, help="Include a coarse, full-canvas span map")
    overview.add_argument("--layer", help="Focus bounds, landmarks, and nearby pairs on this layer")
    read = actions.add_parser("read", help="Read exact horizontal or vertical spans")
    read.add_argument("--layer", help="Read one layer, or focus the stack on its ink")
    read.add_argument("--stack", action="store_true", help="Show every layer at each span, top first")
    read.add_argument("--axis", choices=("x", "y"), default="y", help="x bands read down; y bands read across")
    read.add_argument("--box", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"))

    contacts = actions.add_parser("contacts", help="Locate separate contact and near-contact sites for two layers")
    contacts.add_argument("first")
    contacts.add_argument("second")
    contact_scope = contacts.add_mutually_exclusive_group()
    contact_scope.add_argument("--paint", action="store_true", help="Include opaque white when measuring contact")
    contact_scope.add_argument("--visible", action="store_true", help="Use only black pixels visible in the composite")
    contacts.add_argument("--box", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"))
    contacts.add_argument("--page", type=int, default=1, help="Show eight sites per page")

    trace = actions.add_parser("trace", help="Follow exact outlines, holes, or empty space")
    trace.add_argument("--layer")
    material = trace.add_mutually_exclusive_group()
    material.add_argument("--white", action="store_true", help="Trace the named layer's opaque white")
    material.add_argument("--paint", action="store_true", help="Trace the named layer's combined silhouette")
    trace.add_argument("--box", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"))
    material.add_argument("--empty", action="store_true", help="Trace transparent space within the view")
    trace.add_argument("--list", action="store_true", help="List outlines without their vertices")
    trace.add_argument("--index", type=int, help="Show one outline by number")
    trace.add_argument("--vertices", type=int, nargs=2, metavar=("START", "STOP"),
                       help="Read a half-open vertex range of the selected closed path")
    trace.add_argument("--within", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"),
                       help="Find vertex ranges inside a box without changing outline numbering")

    compare = actions.add_parser("compare", help="Read directions through an ordered list of landmarks")
    compare.add_argument("first")
    compare.add_argument("second")
    compare.add_argument("rest", metavar="MARK", nargs="*")
    edit = actions.add_parser("edit", help="Preview a batch of edits")
    edit.add_argument("patch", help="Text edit file, or - for stdin")
    edit.add_argument("--write", type=Path, help="Save the result to this drawing file")
    edit.add_argument("--box", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"),
                      help="Crop the before/after stack views or the exact changes")
    edit.add_argument("--changes", action="store_true", help="Show exact changed spans and changes in visible ink")

    render = actions.add_parser("render", help="Render the black-and-white composite to PNG")
    render.add_argument("output", type=Path)
    render.add_argument("--scale", type=int, default=1)


def run_drawing(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    try:
        drawing = parse(args.source.read_text(encoding="utf-8-sig"))
        if args.action == "overview":
            print(drawing.overview(args.step, layer=args.layer))
        elif args.action == "read":
            box = tuple(args.box) if args.box else drawing.canvas
            print(drawing.read(box, layer=args.layer, vertical=args.axis == "x", stack=args.stack))
        elif args.action == "contacts":
            print(contacts_text(drawing, args))
        elif args.action == "trace":
            print(trace_text(drawing, args))
        elif args.action == "compare":
            print(drawing.compare(args.first, args.second, *args.rest))
        elif args.action == "edit":
            patch = sys.stdin.read() if args.patch == "-" else Path(args.patch).read_text(encoding="utf-8-sig")
            edited, summary = apply_edits(drawing, patch)
            box = tuple(args.box) if args.box else drawing.canvas
            drawing.check_box(box)
            print(summary)
            if args.changes:
                print(f"Exact changes | {box_text(box)}")
                lines = list(exact_changes(drawing, edited, box))
                print("\n".join(lines) if lines else "No pixel changes in this box.")
            elif args.box:
                print("before", drawing.read(box, layer=None, vertical=False, stack=True))
                print("after", edited.read(box, layer=None, vertical=False, stack=True))
            if args.write:
                _atomic_write_if_changed(args.write, edited.to_text().encode("utf-8"))
        elif args.action == "render":
            drawing.render(args.scale).save_png(args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 0


def trace_text(drawing: Drawing, args: argparse.Namespace) -> str:
    if args.vertices is not None and (args.index is None or args.list):
        raise ValueError("--vertices requires --index and the vertex view")
    if args.within is not None:
        if args.index is None or any((args.vertices, args.list, args.box)):
            raise ValueError("--within requires --index and the full path without --vertices, --list, or --box")
        within = tuple(args.within)
        drawing.check_box(within)
    box = tuple(args.box) if args.box else drawing.canvas
    drawing.check_box(box)
    if args.empty:
        target = (drawing.layer(args.layer).paint() if args.layer is not None
                  else scan.coverage([layer.paint() for layer in drawing.layers.values()]))
    elif args.white or args.paint:
        if args.layer is None:
            raise ValueError("--white and --paint require --layer")
        layer = drawing.layer(args.layer)
        target = layer.white if args.white else layer.paint()
    else:
        target = drawing.mask(args.layer)
    mask = scan.clip(target, box)
    if args.empty:
        mask = scan.subtract(scan.rectangles((box,)), mask)
    subject = args.layer or "composite"
    region = "empty space" if args.empty else "opaque white" if args.white else "paint" if args.paint else "ink"
    crop = " | clipped to crop edges" if args.box else ""
    lines = [f"{subject} | {region} | {box_text(box)}{crop}"]
    selected = False
    for index, path in enumerate(scan.contours(mask), start=1):
        if args.index is not None and index != args.index:
            continue
        selected = True
        xs, ys = zip(*path, strict=True)
        twice_area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(path[:-1], path[1:], strict=True))
        kind = "outer" if twice_area > 0 else "hole"
        lines.append(f"{index} {kind} | {box_text((min(xs), min(ys), max(xs), max(ys)))} | {len(path) - 1} corners")
        if args.within is not None:
            lines.extend(trace_ranges(path, within))
        elif not args.list:
            if args.vertices is not None:
                start, stop = args.vertices
                if not 0 <= start < stop <= len(path):
                    raise ValueError(f"Vertex range must be within [0,{len(path)})")
                lines.append(f"vertices [{start},{stop}) of {len(path)} (including closing vertex)")
                path = path[start:stop]
            lines.append(" ".join(f"({x},{y})" for x, y in path))
        if args.index is not None:
            break
    if not selected:
        if args.index is not None:
            raise ValueError(f"No outline {args.index} in this view")
        lines.append("No outlines.")
    return "\n".join(lines)


def trace_ranges(path: tuple[scan.Point, ...], box: scan.Box) -> list[str]:
    x0, y0, x1, y1 = box
    lines = [f"Vertices within {box_text(box)} (bounds included)"]
    size = len(path) - 1
    ranges: list[tuple[int, int]] = []
    for inside, edges in groupby(enumerate(pairwise(path)), key=lambda edge: all(
        x0 <= x <= x1 and y0 <= y <= y1 for x, y in edge[1]
    )):
        if inside:
            start, _ = next(edges)
            ranges.append((start, max((index for index, _ in edges), default=start) + 1))
    if not ranges:
        return [*lines, "No full edges in this box."]
    if ranges == [(0, size)]:
        return [*lines, f"Full outline | {size} edges | choose distinct indices in [0,{size})"]
    if ranges[0][0] == 0 and ranges[-1][1] == size:
        _, end = ranges.pop(0)
        start, _ = ranges.pop()
        ranges.append((start, size + end))
    for start, end in ranges:
        a, b = path[start], path[end % size]
        count = end - start
        lines.append(f"{start} ({a[0]},{a[1]}) -> {end % size} ({b[0]},{b[1]}) | {count} {'edge' if count == 1 else 'edges'}")
    return lines


def contacts_text(drawing: Drawing, args: argparse.Namespace) -> str:
    if args.first == args.second:
        raise ValueError("Choose two different layers")
    if args.page <= 0:
        raise ValueError("Page must be positive")
    box = tuple(args.box) if args.box else drawing.canvas
    drawing.check_box(box)
    first, second = (drawing.layer(name) for name in (args.first, args.second))
    subject = "authored black ink"
    if args.visible:
        visible = drawing.visible_ink()
        a, b = visible[args.first], visible[args.second]
        subject = "visible black ink"
    elif args.paint:
        a, b = first.paint(), second.paint()
        subject = "all paint"
    else:
        a, b = first.ink, second.ink
    a, b = scan.clip(a, box), scan.clip(b, box)
    labels = {
        scan.ProximityKind.OVERLAP: "overlapping px",
        scan.ProximityKind.EDGE: "shared edges",
        scan.ProximityKind.CORNER: "corner pairs",
        scan.ProximityKind.GAP: "one-pixel gap pairs",
    }
    sites = [
        (count, bounds, label)
        for kind, label in labels.items()
        for count, bounds in sorted(scan.contact_sites(a, b, kind), key=lambda site: (-site[0], site[1]))
    ]
    lines = [f"{args.first} / {args.second} | {subject} | {len(sites)} {'site' if len(sites) == 1 else 'sites'}"]
    start = (args.page - 1) * 8
    if start and start >= len(sites):
        raise ValueError(f"No contact sites on page {args.page}")
    stop = min(start + 8, len(sites))
    for index, (count, bounds, label) in enumerate(sites[start:stop], start + 1):
        coordinates = " ".join(map(str, bounds))
        if count == 1:
            label = label.removesuffix("s")
        lines.append(f"{index} | {count} {label} | read --stack --box {coordinates}")
    if stop < len(sites):
        remaining = len(sites) - stop
        lines.append(f"+{remaining} more {'site' if remaining == 1 else 'sites'} | --page {args.page + 1}")
    return "\n".join(lines)
