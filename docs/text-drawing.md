# Text drawing workspace

`spatial draw` opens a black-and-white drawing expressed in scanlines. The
origin is the upper left. Coordinates are integers, with x increasing right
and y increasing down. Every interval includes its start and excludes its end.

```text
canvas 64 48
# An outline and a mark share canvas coordinates.

layer outline
mark corner 10 7 # Top-left corner
y[7,8)    x[10,18)             # Top edge
y[8,12)   x[10,11) x[17,18)    # Side edges
y[12,13)  x[10,18)             # Bottom edge

layer mark
y[9,11)   x[14,15)
white y[9,11) x[15,16)        # Opaque white beside the mark
```

Layers are ordered from bottom to top. Each band repeats the listed spans on
all its rows. A band is black by default. Prefix it with `white` for opaque
white that covers lower layers. Each layer has at most one paint color at
each pixel. Unlisted positions let the layers below show through and render
as white when the entire stack is transparent. A standalone `#` comment
belongs to the canvas or current layer. A comment following a band describes
that y range. The equivalent standalone form is `note y[7,8) # Top edge`.
Landmarks are authored coordinates and can point anywhere on the canvas.

## Read from the whole drawing to the detail

```text
spatial draw examples/hello-earth.spans overview
spatial draw examples/hello-earth.spans overview --layer glove
spatial draw examples/hello-earth.spans overview --step 6
spatial draw examples/hello-earth.spans compare shoulder tip
spatial draw examples/hello-earth.spans compare shoulder elbow cuff tip
spatial draw examples/hello-earth.spans read --layer glove
spatial draw examples/hello-earth.spans read --stack --box 33 12 40 21
spatial draw examples/hello-earth.spans read --stack --layer glove --axis x
spatial draw examples/hello-earth.spans trace --layer glove --list
spatial draw examples/hello-earth.spans trace --layer glove --index 1 --vertices 0 8
```

- The overview gives paint bounds and landmarks, followed by up to eight nearby
  layer pairs. For each pair it shows the closest relationship with example
  coordinates based on authored black ink. In order of closeness, that can be
  shared pixels, shared pixel edges, corner contact, or a straight one-pixel
  gap between the layers. Use `--layer NAME` to see every nearby pair for one layer and
  `read --stack --box` to inspect the named region. The optional block map
  rounds visible black ink outward to the requested block size.
- `read` reads the whole canvas by default. A box takes `X0 Y0 X1 Y1`.
  The default y bands read left to right. With `--axis x`, each band reads down.
  In a layer read, `=white` labels opaque white. Stack spans list contributors
  from top to bottom. For example, `x[745,746)=right-twin-tail:white>backdrop`
  means the tail's white covers the backdrop's black. A dot means the stack is
  transparent. Combining `--stack` and `--layer` focuses on that layer's paint.
- `trace` returns ordered corners on pixel edges. It defaults to black ink.
  Use `--layer NAME --white` for white paint, `--layer NAME --paint` for the
  combined silhouette, or `--empty` for transparent space. A crop can introduce
  new edges along its boundary. Outline numbers refer to the current view.
  A vertex range lets you read part of a long path.
- Pass landmarks to `compare` in the order you want to follow. It reports
  right, left, up, and down offsets for each step, plus the overall offset
  for three or more marks. Use `layer:mark` for names that occur more than
  once. Comments and landmarks
  express the author's interpretation and can be revised independently of ink.

## Find where two layers meet

```text
spatial draw examples/miku-480p/miku-opaque.spans contacts headset right-twin-tail --paint
spatial draw examples/miku-480p/miku-opaque.spans read --stack --box 513 79 552 120
```

`contacts` reports separate sites for a pair of layers. It measures authored
black by default. Use `--paint` to include white, or `--visible` to use only
the black pixels each layer owns in the composite. Each site gives a count
and a box to pass to `read --stack`. Use `--box` to focus on one area and
`--page` to read more than eight sites.

Overlap, shared edges, corners, and straight one-pixel gaps are grouped
separately. Each group joins witnesses that meet along an edge or at a corner.
Edge, corner, and gap endpoints belong exclusively to one of the two measured
masks. The pixel between the endpoints of a gap is clear of both measured masks.
Read the stack to see contributions from other layers.

## Preview and save an edit

```text
spatial draw examples/hello-earth.spans edit examples/hello-earth.edit --box 33 12 40 21
spatial draw examples/hello-earth.spans edit examples/hello-earth.edit --write examples/out/hello-earth-revised.spans
spatial draw examples/out/hello-earth-revised.spans render examples/out/hello-earth.png --scale 10
```

Use `add LAYER y[top,bottom) x[left,right)` to paint black,
`white LAYER y[top,bottom) x[left,right)` to paint white, and
`erase LAYER y[top,bottom) x[left,right)` to clear either color.
`move LAYER DX DY` moves both colors. Append `x[left,right) y[top,bottom)`
to select a box. Incoming paint takes precedence over existing paint on
that layer, and the moved paint must fit the canvas.
Use `mark LAYER NAME X Y # optional note` to update a landmark explicitly.
By default, moves leave landmarks and row notes at their authored coordinates.
Use `move LAYER DX DY with-annotations` to carry them with a whole-layer move.
The paint, landmarks, and row notes must all fit inside the canvas.
The preview reports changes to layer paint, retained ink that becomes visible
or covered, and changes in authored black-ink proximity. With `--box`, it
shows the before-and-after stack in that rectangle. Add `--changes` to read
the exact added and removed spans in the rectangle, including changes in
visible black ownership. Without a box, `--changes` reports the whole canvas.

## Bend one section of an outline

```text
spatial draw examples/miku-480p/miku-opaque.spans trace --layer right-twin-tail --paint --index 1 --within 725 255 790 335
spatial draw examples/miku-480p/miku-opaque.spans edit examples/miku-480p/right-tail-bend.edit --changes --box 742 267 749 272
```

`--within` gives usable start and stop indices for arcs whose edges fit in
the box, keeping the indices of the full outline. When a box contains the
whole outline, use `--vertices START STOP` to read a smaller range and choose
two distinct anchors. Use the same material for the bend as for the trace
(`black`, `white`, or `paint`).

```text
bend right-twin-tail paint 1 208 303 x[727,785) y[255,331) via 750 280 774 299 stroke 2
```

The bend follows the outline from vertex 208 to vertex 303 and keeps those
endpoints fixed in canvas coordinates. A range can wrap past vertex zero.
One control point makes a quadratic curve and two make a cubic curve.
Endpoints, selected edges, and control points must fit within the bend box
(boundary coordinates included). Controls must progress toward the last
endpoint. A curve that would cut across or sweep over an unselected edge of
the chosen material is rejected.

A `paint` bend keeps existing black inside the new silhouette and fills
new area with opaque white. Optional `stroke N` paints black within `N`
pixels of the curve inside the new silhouette and the bend box. Preview the
exact spans before saving. `--write` saves black and white spans, so another
edit can read or change any affected row directly.
