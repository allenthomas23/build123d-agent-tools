# build123d tips

- Inspect unfamiliar APIs with Python's `inspect.signature`.
- Use `Align.MIN` on Z to start on the plate. Hole tools cut along the workplane's negative Z.
- Select edges immediately after creating them. Fillet before a difficult cut.
- `fit.gap()` is per side. `fit.hole()` and `fit.screw()` already include compensation.
- Use `printer` limits. Keep load paths within layers. Prefer chamfers underneath.
- Validate a tight fit with a small test piece. The geometry checks cannot predict real tolerances.
