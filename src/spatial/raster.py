from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from math import ceil, floor
from pathlib import Path as FilePath
from struct import pack
from zlib import compress, crc32

from .geometry import Point, point_in_polygon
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

Color = tuple[int, int, int, int]

NAMED_COLORS: dict[str, Color] = {
    "black": (0, 0, 0, 255),
    "white": (255, 255, 255, 255),
    "red": (255, 0, 0, 255),
    "green": (0, 128, 0, 255),
    "blue": (0, 0, 255, 255),
    "transparent": (0, 0, 0, 0),
    "none": (0, 0, 0, 0),
}


@dataclass(slots=True)
class RasterImage:
    width: int
    height: int
    pixels: bytearray

    @classmethod
    def blank(
        cls,
        width: int,
        height: int,
        background: Color = (255, 255, 255, 0),
    ) -> RasterImage:
        return cls(width, height, bytearray(background * (width * height)))

    def blend(self, x: int, y: int, color: Color) -> None:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return
        offset = (y * self.width + x) * 4
        source_alpha = color[3] / 255
        destination_alpha = self.pixels[offset + 3] / 255
        output_alpha = source_alpha + destination_alpha * (1 - source_alpha)
        if output_alpha == 0:
            self.pixels[offset : offset + 4] = b"\0\0\0\0"
            return
        for channel in range(3):
            source = color[channel] / 255
            destination = self.pixels[offset + channel] / 255
            value = (
                source * source_alpha
                + destination * destination_alpha * (1 - source_alpha)
            ) / output_alpha
            self.pixels[offset + channel] = round(value * 255)
        self.pixels[offset + 3] = round(output_alpha * 255)

    def save_png(self, path: str | FilePath) -> None:
        output = FilePath(path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(self.to_png())

    def to_png(self) -> bytes:
        raw = b"".join(
            b"\0"
            + bytes(self.pixels[row * self.width * 4 : (row + 1) * self.width * 4])
            for row in range(self.height)
        )
        signature = b"\x89PNG\r\n\x1a\n"
        return (
            signature
            + _chunk(b"IHDR", pack(">IIBBBBB", self.width, self.height, 8, 6, 0, 0, 0))
            + _chunk(b"IDAT", compress(raw, 9))
            + _chunk(b"IEND", b"")
        )

    def difference(self, other: RasterImage) -> tuple[float, RasterImage]:
        if (self.width, self.height) != (other.width, other.height):
            raise ValueError("Raster dimensions must match")
        result = RasterImage.blank(self.width, self.height)
        changed = 0
        for offset in range(0, len(self.pixels), 4):
            delta = max(
                abs(self.pixels[offset + channel] - other.pixels[offset + channel])
                for channel in range(4)
            )
            if delta:
                changed += 1
                pixel = offset // 4
                result.blend(
                    pixel % self.width,
                    pixel // self.width,
                    (255, 32, 64, min(255, delta * 3)),
                )
        return changed / (self.width * self.height), result


def render_raster(
    scene: SceneProtocol,
    path: str | FilePath | None = None,
    *,
    scale: float = 1.0,
    background: str = "transparent",
    include_guides: bool = False,
    roles: set[str] | None = None,
) -> RasterImage:
    image = RasterImage.blank(
        max(1, ceil(scene.width * scale)),
        max(1, ceil(scene.height * scale)),
        parse_color(background),
    )
    nodes = [
        node
        for node in scene.nodes
        if not isinstance(node, Group)
        and (node.visible or (include_guides and node.guide))
        and (roles is None or node.role in roles)
    ]
    for node in sorted(nodes, key=lambda item: (item.z, item.full_id)):
        _draw_node(image, node, scale)
    if path is not None:
        image.save_png(path)
    return image


def _draw_node(image: RasterImage, node: Node, scale: float) -> None:
    opacity = float(node.style.get("opacity", 1))
    fill_opacity = opacity * float(node.style.get("fill_opacity", 1))
    stroke_opacity = opacity * float(node.style.get("stroke_opacity", 1))
    fill = parse_color(str(node.style.get("fill", "none")), fill_opacity)
    stroke = parse_color(str(node.style.get("stroke", "#20242b")), stroke_opacity)
    width = max(1, round(float(node.style.get("stroke_width", 1)) * scale))
    if isinstance(node, Circle):
        points = [
            Point(point.x * scale, point.y * scale) for point in node.to_polygon(64)
        ]
        _draw_polygon(image, points, fill, stroke, width)
    elif isinstance(node, Ellipse):
        points = [
            Point(point.x * scale, point.y * scale) for point in node.to_polygon(64)
        ]
        _draw_polygon(image, points, fill, stroke, width)
    elif isinstance(node, Rect):
        points = [
            Point(point.x * scale, point.y * scale) for point in node.to_polygon()
        ]
        _draw_polygon(image, points, fill, stroke, width)
    elif isinstance(node, CompoundRegion):
        for points, additive in node.contours:
            color = fill if additive else (0, 0, 0, 0)
            _draw_polygon(
                image,
                [Point(point.x * scale, point.y * scale) for point in points],
                color,
                stroke if additive else (0, 0, 0, 0),
                width,
                erase=not additive,
            )
    elif isinstance(node, Polygon):
        _draw_polygon(
            image,
            [Point(point.x * scale, point.y * scale) for point in node.points],
            fill,
            stroke,
            width,
        )
    elif isinstance(node, Polyline):
        points = [Point(point.x * scale, point.y * scale) for point in node.points]
        if node.closed:
            _draw_polygon(image, points, fill, stroke, width)
        else:
            _draw_polyline(image, points, stroke, width)
    elif isinstance(node, Line):
        _draw_line(
            image,
            Point(node.start.x * scale, node.start.y * scale),
            Point(node.end.x * scale, node.end.y * scale),
            stroke,
            width,
        )
    elif isinstance(node, Path):
        points = [Point(point.x * scale, point.y * scale) for point in node.flatten()]
        if any(command == "Z" for command, _ in node.commands):
            _draw_polygon(image, points, fill, stroke, width)
        else:
            _draw_polyline(image, points, stroke, width)
    elif isinstance(node, Text):
        # A deterministic text placeholder keeps raster diffs meaningful without
        # introducing a platform font dependency.
        bounds = node.bounds
        _draw_polygon(
            image,
            [
                Point(bounds.left * scale, bounds.top * scale),
                Point(bounds.right * scale, bounds.top * scale),
                Point(bounds.right * scale, bounds.bottom * scale),
                Point(bounds.left * scale, bounds.bottom * scale),
            ],
            fill if fill[3] else stroke,
            (0, 0, 0, 0),
            0,
        )


def _draw_polygon(
    image: RasterImage,
    points: list[Point],
    fill: Color,
    stroke: Color,
    width: int,
    *,
    erase: bool = False,
) -> None:
    if len(points) < 3:
        return
    if fill[3] or erase:
        minimum_y = max(0, floor(min(point.y for point in points)))
        maximum_y = min(image.height - 1, ceil(max(point.y for point in points)))
        minimum_x = max(0, floor(min(point.x for point in points)))
        maximum_x = min(image.width - 1, ceil(max(point.x for point in points)))
        for y in range(minimum_y, maximum_y + 1):
            for x in range(minimum_x, maximum_x + 1):
                if point_in_polygon(Point(x + 0.5, y + 0.5), points):
                    if erase:
                        offset = (y * image.width + x) * 4
                        image.pixels[offset : offset + 4] = b"\0\0\0\0"
                    else:
                        image.blend(x, y, fill)
    if stroke[3] and width:
        _draw_polyline(image, points + [points[0]], stroke, width)


def _draw_polyline(
    image: RasterImage,
    points: Iterable[Point],
    color: Color,
    width: int,
) -> None:
    items = list(points)
    for start, end in zip(items, items[1:], strict=False):
        _draw_line(image, start, end, color, width)


def _draw_line(
    image: RasterImage,
    start: Point,
    end: Point,
    color: Color,
    width: int,
) -> None:
    x0, y0 = round(start.x), round(start.y)
    x1, y1 = round(end.x), round(end.y)
    dx = abs(x1 - x0)
    sx = 1 if x0 < x1 else -1
    dy = -abs(y1 - y0)
    sy = 1 if y0 < y1 else -1
    error = dx + dy
    radius = max(0, width // 2)
    while True:
        for oy in range(-radius, radius + 1):
            for ox in range(-radius, radius + 1):
                if ox * ox + oy * oy <= radius * radius + 1:
                    image.blend(x0 + ox, y0 + oy, color)
        if x0 == x1 and y0 == y1:
            break
        twice = 2 * error
        if twice >= dy:
            error += dy
            x0 += sx
        if twice <= dx:
            error += dx
            y0 += sy


def parse_color(value: str, opacity: float = 1.0) -> Color:
    normalized = value.strip().lower()
    if normalized in NAMED_COLORS:
        color = NAMED_COLORS[normalized]
    elif normalized.startswith("#"):
        raw = normalized[1:]
        if len(raw) == 3:
            raw = "".join(character * 2 for character in raw)
        if len(raw) == 6:
            raw += "ff"
        color = tuple(int(raw[index : index + 2], 16) for index in range(0, 8, 2))  # type: ignore[assignment]
    elif normalized.startswith("rgb("):
        channels = [int(part.strip()) for part in normalized[4:-1].split(",")]
        color = (channels[0], channels[1], channels[2], 255)
    else:
        color = (0, 0, 0, 255)
    return color[:3] + (round(color[3] * max(0, min(1, opacity))),)


def _chunk(kind: bytes, data: bytes) -> bytes:
    return (
        pack(">I", len(data))
        + kind
        + data
        + pack(">I", crc32(kind + data) & 0xFFFFFFFF)
    )
