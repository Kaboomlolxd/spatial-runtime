"""A single scene exercising the complete Spatial Runtime workflow."""

from spatial import (
    Circle,
    CurlField,
    Frame,
    Grammar,
    Pattern,
    Perspective,
    Point,
    Polygon,
    Rect,
    Scene,
    Skeleton,
    Surface,
    Tube,
    radial_repeat,
    scatter_inside,
)


def build_scene() -> Scene:
    scene = Scene(800, 600, id="complete-demo")
    scene.styles.register("fill", "accent", fill="#ffb454")

    scene.add(
        Rect(
            0,
            0,
            800,
            600,
            id="paper",
            role="structural",
            style=scene.styles.resolve(fill="paper", stroke="none"),
            metadata={"occupancy_symbol": "P"},
        )
    )

    stage = scene.group(
        "stage",
        frame=Frame(Point(400, 330), 680, 460),
        tags={"composition", "structure"},
        role="structural",
    )

    rig = Skeleton("rig")
    rig.joint("root", (315, 430), fixed=True)
    rig.connect("root", "torso", length=130, angle=-90)
    rig.connect("torso", "neck", length=65, angle=-82)
    rig.connect("neck", "gesture", length=105, angle=-30)
    scene.add(rig, parent=stage)

    body = Tube.around(
        rig,
        chain=("root", "torso", "neck", "gesture"),
        width_profile=[72, 58, 28, 8],
        id="body",
        tags={"character", "silhouette"},
        role="structural",
        style=scene.styles.resolve(fill="accent", outline="bold"),
        metadata={"occupancy_symbol": "B", "collision": True},
    )
    scene.add(body, parent=stage)

    head = Circle(
        rig.joints["neck"].point + Point(5, -34),
        36,
        id="head",
        tags={"character", "face"},
        role="structural",
        style={"fill": "#ffd8ad", "stroke": "#17131f", "stroke_width": 4},
        metadata={"occupancy_symbol": "H", "collision": True, "may_cover": ["stage.body"]},
    )
    scene.add(head, parent=stage)
    scene.relate("attached", "stage.head", "stage.body", at="neck")

    orbit = radial_repeat(
        Circle((0, 0), 5, id="spark", style={"fill": "#6dd5ed", "stroke": "none"}),
        center=(580, 180),
        radius=62,
        count=12,
        id="orbit",
    )
    orbit.role = "detail"
    scene.add(orbit, parent=stage)

    scatter_region = Polygon(
        [(475, 340), (720, 320), (730, 505), (500, 500)],
        id="scatter_region",
        guide=True,
        visible=False,
        role="guide",
    )
    scene.add(scatter_region, parent=stage)
    dust = scatter_inside(
        Circle((0, 0), 2.5, id="dust", style={"fill": "#6f7f95", "stroke": "none"}),
        scatter_region,
        count=30,
        seed="complete-demo",
        variation=0.25,
        id="dust",
    )
    dust.role = "detail"
    scene.add(dust, parent=stage)

    wind = CurlField(Point(570, 390), strength=1)
    trace = wind.trace((520, 390), steps=45, step_size=4, id="flow")
    trace.role = "detail"
    trace.style.update({"fill": "none", "stroke": "#8a70d6", "stroke_width": 2})
    scene.add(trace, parent=stage)

    surface = Surface.from_boundaries(
        top=[(70, 465), (235, 450)],
        right=[(235, 450), (250, 550)],
        bottom=[(70, 560), (250, 550)],
        left=[(70, 465), (70, 560)],
        id="cloth",
        style={"fill": "#b8e0d2", "stroke": "#4f766b", "stroke_width": 2},
        role="structural",
    )
    scene.add(surface, parent=stage)
    pattern = (
        Pattern()
        .repeat_rows(4, 6)
        .offset_alternate_rows(0.5)
        .follow_surface("stage.cloth")
        .generate(surface.bounds, cell_size=(28, 22), id="cloth_pattern")
    )
    pattern.role = "detail"
    for tile in pattern.children:
        tile.style.update({"fill": "none", "stroke": "#4f766b", "stroke_width": 0.7})
    scene.add(pattern, parent=stage)

    tree = (
        Grammar("branch")
        .split(angle=24, branches=2)
        .shrink(0.68)
        .repeat(depth=4)
        .generate(start=(120, 450), length=54, id="grammar_tree")
    )
    tree.role = "detail"
    for segment in tree.children:
        segment.style.update({"stroke": "#335c4b", "stroke_width": 3})
    scene.add(tree, parent=stage)

    perspective = Perspective.two_point(
        horizon_y=120,
        left_vp=(-300, 120),
        right_vp=(1100, 120),
    )
    box = perspective.box(origin=(535, 490), width=90, depth=120, height=72, id="box")
    box.role = "structural"
    for face in box.children:
        face.style.update({"fill": "#c8b6ff", "stroke": "#493d70", "stroke_width": 2})
    scene.add(box, parent=stage)

    scene.snapshot("constructed")
    scene["stage.head"].set_lod(summary="head: circular face attached to body")
    scene.snapshot("final")
    return scene


scene = build_scene()
