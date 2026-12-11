"""A fully semantic portrait demonstrating the Spatial Runtime MVP."""

from spatial import Component, Ellipse, Frame, Group, Line, Path, Point, Scene, layer


class Head(Component):
    def build(self, ctx):
        assert self.frame is not None
        frame = self.frame

        axis = Line.vertical(
            frame.center.x,
            frame.bounds.top,
            frame.bounds.bottom,
            id="axis",
            tags={"guide", "symmetry"},
            style={"stroke": "#5aa9e6", "stroke_dasharray": "5 4"},
        )
        ctx.guides.add(axis)

        skull = Ellipse(
            frame.center,
            frame.width / 2,
            frame.height / 2,
            id="skull",
            tags={"face", "skin", "structure"},
            style={"fill": "#f2c9a5", "stroke": "#342a2a", "stroke_width": 3},
            metadata={"occupancy_symbol": "F"},
        )
        ctx.add(skull)

        self.anchor("crown", frame.point(0, -1))
        self.anchor("chin", frame.point(0, 1))
        self.anchor("left_temple", frame.point(-0.78, -0.43))
        self.anchor("right_temple", frame.point(0.78, -0.43))
        self.anchor("face_center", frame.center)

    @layer(z=-10)
    def hair_back(self, ctx):
        assert self.frame is not None
        frame = self.frame
        hair = (
            Path(frame.point(-0.95, 0.75), id="hair_back", tags={"hair", "mass"})
            .curve_by(direction="up-left", distance=170, bend=-0.28)
            .curve_by(direction="up-right", distance=220, bend=0.35)
            .curve_by(direction="down-right", distance=240, bend=0.25)
            .curve_by(direction="down-left", distance=250, bend=0.2)
            .close()
        )
        hair.style.update(
            {"fill": "#272333", "stroke": "#17131f", "stroke_width": 4}
        )
        hair.metadata["occupancy_symbol"] = "H"
        ctx.add(hair)

    @layer(z=20)
    def eyes(self, ctx):
        assert self.frame is not None
        frame = self.frame
        eyes = Group(id="eyes", tags={"face", "eyes"})
        for side, x in (("left", -0.27), ("right", 0.27)):
            eye_frame = frame.child(center=(x, -0.20), width=0.22, height=0.10)
            eye = Ellipse(
                eye_frame.center,
                eye_frame.width / 2,
                eye_frame.height / 2,
                id=side,
                tags={"eye", side},
                style={"fill": "#fffaf2", "stroke": "#352c35", "stroke_width": 2},
                metadata={"occupancy_symbol": "E"},
            )
            eye.anchor("pupil", eye_frame.center)
            eyes.add(eye)
        ctx.add(eyes)

    @layer(z=30, depends_on=("eyes",))
    def nose_and_mouth(self, ctx):
        assert self.frame is not None
        frame = self.frame
        nose = (
            Path(frame.point(0, -0.08), id="nose", tags={"face", "nose"})
            .curve_by(direction="down-left", distance=50, bend=0.12)
            .curve_by(direction="right", distance=18, bend=-0.18)
        )
        nose.anchor("tip", frame.point(0, 0.22))
        nose.style.update({"fill": "none", "stroke": "#8f5f55", "stroke_width": 2})
        nose.metadata["occupancy_symbol"] = "N"
        ctx.add(nose)

        mouth = (
            Path(frame.point(-0.17, 0.47), id="mouth", tags={"face", "mouth"})
            .curve_by(direction="right", distance=48, bend=-0.12)
        )
        mouth.style.update({"fill": "none", "stroke": "#9d4f62", "stroke_width": 3})
        mouth.metadata["occupancy_symbol"] = "M"
        ctx.add(mouth)

    @layer(z=50, depends_on=("eyes",))
    def bangs(self, ctx):
        assert self.frame is not None
        frame = self.frame
        bangs = Group(id="bangs", tags={"hair", "detail"})
        starts = (-0.68, -0.36, -0.04, 0.28, 0.58)
        for index, x in enumerate(starts):
            strand = (
                Path(
                    frame.point(x, -0.97),
                    id=f"strand_{index:02d}",
                    tags={"hair", "strand"},
                )
                .curve_by(
                    direction="down-right" if x < 0 else "down-left",
                    distance=115 + index * 6,
                    bend=0.12 if x < 0 else -0.12,
                )
            )
            strand.style.update(
                {"fill": "none", "stroke": "#272333", "stroke_width": 12}
            )
            strand.metadata.update(
                {
                    "occupancy_symbol": "H",
                    "must_not_cover": ["hero.head.eyes.left", "hero.head.eyes.right"],
                }
            )
            bangs.add(strand)
        ctx.add(bangs)


def build_scene() -> Scene:
    drawing = Scene(width=600, height=600)
    hero = drawing.group(
        "hero",
        frame=Frame(Point(300, 310), 420, 520),
        tags={"character"},
    )
    head = Head(
        id="head",
        frame=Frame(Point(300, 275), 250, 350),
        tags={"face", "component", "focal"},
    )
    drawing.add(head, parent=hero)

    drawing.constrain(
        "hero.head.eyes.left.center",
        vertically_aligned_with="hero.head.eyes.right.center",
    )
    drawing.constrain(
        "hero.head.mouth.center",
        horizontally_aligned_with="hero.head.nose.tip",
    )
    drawing.solve_constraints()
    drawing.snapshot("initial")
    return drawing


scene = build_scene()

