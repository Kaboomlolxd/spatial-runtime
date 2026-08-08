from __future__ import annotations

from pathlib import Path as FilePath

from .node import Group, Node
from .primitives import (
    Circle,
    CompoundRegion,
    Ellipse,
    Line,
    Path,
    Polygon,
    Polyline,
    Rect,
    Text,
)
from .protocols import SceneProtocol
from .raster import parse_color


def render_pdf(scene: SceneProtocol, path: str | FilePath | None = None) -> bytes:
    commands: list[str] = []
    for node in sorted(scene.nodes, key=lambda item: (item.z, item.full_id)):
        if isinstance(node, Group) or not node.visible or node.guide:
            continue
        commands.extend(_node_commands(node, scene.height))
    stream = "\n".join(commands).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {scene.width:g} {scene.height:g}] "
            "/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
        ).encode(),
        b"<< /Length "
        + str(len(stream)).encode()
        + b" >>\nstream\n"
        + stream
        + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = _assemble(objects)
    if path is not None:
        output = FilePath(path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(pdf)
    return pdf


def _node_commands(node: Node, height: float) -> list[str]:
    fill = parse_color(str(node.style.get("fill", "none")))
    stroke = parse_color(str(node.style.get("stroke", "#20242b")))
    width = float(node.style.get("stroke_width", 1))
    setup = [
        f"{stroke[0] / 255:g} {stroke[1] / 255:g} {stroke[2] / 255:g} RG",
        f"{fill[0] / 255:g} {fill[1] / 255:g} {fill[2] / 255:g} rg",
        f"{width:g} w",
    ]
    operator = "B" if fill[3] and stroke[3] else "f" if fill[3] else "S"
    if isinstance(node, Line):
        return setup + [
            f"{node.start.x:g} {height - node.start.y:g} m "
            f"{node.end.x:g} {height - node.end.y:g} l S"
        ]
    if isinstance(node, (Polygon, Polyline)):
        if not node.points:
            return []
        points = node.points
        command = f"{points[0].x:g} {height - points[0].y:g} m "
        command += " ".join(
            f"{point.x:g} {height - point.y:g} l" for point in points[1:]
        )
        if node.closed:
            command += " h"
        command += f" {operator}"
        return setup + [command]
    if isinstance(node, CompoundRegion):
        command = ""
        for points, _ in node.contours:
            command += f"{points[0].x:g} {height - points[0].y:g} m "
            command += " ".join(
                f"{point.x:g} {height - point.y:g} l" for point in points[1:]
            )
            command += " h "
        return setup + [command + ("B*" if stroke[3] else "f*")]
    if isinstance(node, Rect):
        rect_points = node.to_polygon()
        command = f"{rect_points[0].x:g} {height - rect_points[0].y:g} m "
        command += " ".join(
            f"{point.x:g} {height - point.y:g} l" for point in rect_points[1:]
        )
        return setup + [command + f" h {operator}"]
    if isinstance(node, Circle):
        return setup + [
            _ellipse_command(
                node.center_point.x,
                height - node.center_point.y,
                node.radius,
                node.radius,
                operator,
            )
        ]
    if isinstance(node, Ellipse):
        return setup + [
            _ellipse_command(
                node.center_point.x,
                height - node.center_point.y,
                node.rx,
                node.ry,
                operator,
            )
        ]
    if isinstance(node, Path):
        command = ""
        for kind, path_points in node.commands:
            if kind == "M":
                command += f"{path_points[0].x:g} {height - path_points[0].y:g} m "
            elif kind == "L":
                command += f"{path_points[0].x:g} {height - path_points[0].y:g} l "
            elif kind == "C":
                command += (
                    " ".join(
                        f"{point.x:g} {height - point.y:g}" for point in path_points
                    )
                    + " c "
                )
            elif kind == "Z":
                command += "h "
        return setup + [command + operator]
    if isinstance(node, Text):
        text = node.text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        return setup + [
            f"BT /F1 {node.font_size:g} Tf {node.position.x:g} {height - node.position.y:g} Td ({text}) Tj ET"
        ]
    return []


def _ellipse_command(cx: float, cy: float, rx: float, ry: float, operator: str) -> str:
    k = 0.5522847498
    return (
        f"{cx + rx:g} {cy:g} m "
        f"{cx + rx:g} {cy + k * ry:g} {cx + k * rx:g} {cy + ry:g} {cx:g} {cy + ry:g} c "
        f"{cx - k * rx:g} {cy + ry:g} {cx - rx:g} {cy + k * ry:g} {cx - rx:g} {cy:g} c "
        f"{cx - rx:g} {cy - k * ry:g} {cx - k * rx:g} {cy - ry:g} {cx:g} {cy - ry:g} c "
        f"{cx + k * rx:g} {cy - ry:g} {cx + rx:g} {cy - k * ry:g} {cx + rx:g} {cy:g} c "
        f"{operator}"
    )


def _assemble(objects: list[bytes]) -> bytes:
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, body in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode())
        output.extend(body)
        output.extend(b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n"
        ).encode()
    )
    return bytes(output)
