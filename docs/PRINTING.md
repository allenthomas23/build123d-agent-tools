# Design for printing

Run `cad printer` for local limits. Ask for the load, heat, movement, mounting and measurements only when they change the design. For photos, get a reference size and any hidden dimensions.

- Use mm and named dimensions. `make()` returns solids or a named dictionary. For mating pieces add `assemble(parts)` with the same names.
- Use `fit.slot()` for widths, `fit.hole()` for vertical holes and `fit.screw()` for hardware. Clearances are included. Choose snug, sliding or loose. For rough measurements use loose and offer a small fit test.
- Use `fit.wall(4)` for four lines and `fit.layers()` for heights. Keep load paths in the layer plane. Reinforce bends with ribs or generous radii. Avoid sharp stress points.
- Start from a stable flat face. Prefer chamfers underneath, teardrops for large horizontal holes and joints for oversized parts. Keep support clear of sockets, threads and enclosed spaces.

## Save choices in the model

```python
PRINT = {"use": "strong", "finish": "polished", "load_axis": "x"}
```

Pick everyday, strong, detail, prototype, fit, outdoor or flexible. Outdoor suggests PETG and flexible suggests TPU. Confirm suitability before use. Use the configured material (default PLA). Verify the loaded spool in Studio. Only direct LAN printing checks a reported spool.

For smoother surfaces choose `finish` smooth (0.12 mm) or polished (0.08 mm, slowest). Standard keeps the usual layer height. An explicit layer wins. Round exposed edges where useful, face the visible side forward to hide the rear seam and keep supports off it. Compare slice times. Never promise gloss.

Fine finishes iron broad, flat PLA tops on single pieces except fit tests. Set `ironing` off for mating surfaces or delicate details, on for a suitable visible top.

Auto orientation compares six faces. Set `down` to keep for an intentional orientation, or name a face. For assemblies use a mapping like `{"base":"bottom","lid":"top"}`. Protect mating faces and lettering. Recheck the rotated preview.

Only override what matters. Keys include material, walls, infill (percent), layer (mm), supports and brim (auto/on/off), and support_type (tree/normal). Use matching command flags for one job. Check the slice for supports, accessible removal and a stable first layer. Redesign if these conflict.
