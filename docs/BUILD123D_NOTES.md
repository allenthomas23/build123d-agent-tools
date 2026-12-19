# build123d notes

Lessons about build123d that cost time to learn. Add to this when an API surprises you and you find what works. Written against build123d 0.15.

## Setup

- build123d 0.15 bundles its own OpenCASCADE bindings (`nanocct`). Don't install or import `OCP`, and don't mix in `cadquery-ocp`.
- Python 3.15 is too new for build123d's dependencies. The project is pinned to 3.13 in `.python-version`.

## Placing things

- Most objects are centered on the origin. Use `align=(Align.CENTER, Align.CENTER, Align.MIN)` to stand a `Box` or `Cylinder` on z = 0.
- `build` centers each part on the plate itself, so a part's own position doesn't matter for printing. In `assemble()`, positions are what get checked.
- To cut into a side face, put a `Plane` there: `with Locations(Plane(origin=(x, y, z), z_dir=(1, 0, 0))):`. `Hole`, `CounterSinkHole` and `CounterBoreHole` cut along **-z_dir** from that origin, so point `z_dir` out of the face the hole starts from.
- `shape.rotate(Axis.X, 180)` and `shape.moved(Location((x, y, z)))` return new shapes; they don't change the original. Use them in `assemble()`.

## Selecting edges and faces

- `part.edges().filter_by(Axis.Z)`: edges parallel to Z (vertical corners).
- `part.edges().group_by(Axis.Z)[-1]`: the edges at the highest Z (the top). `[0]` gives the bottom.
- `part.faces().sort_by(Axis.Z)[-1]`: the top face.
- Select edges right after the feature that created them. Later booleans split and rename edges.

## Booleans and features

- To cut several holes of different sizes in one `BuildPart`, add each with `mode=Mode.SUBTRACT`.
- Engraved text: `with BuildSketch(Plane.XY.offset(top_z)): Text("A", font_size=8)` then `extrude(amount=-depth, mode=Mode.SUBTRACT)`.
- A fillet that fails raises "Failed creating a fillet with radius of …". Use a smaller radius, or fillet before booleans that make the edge complex. A fillet radius can't exceed the thickness next to the edge.
- Hex nut trap: `RegularPolygon(fit.screw("M3").nut_af / 2, 6, major_radius=False)` gives the right across-flats size.
