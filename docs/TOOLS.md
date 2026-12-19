# Project tools

Run with `uv run cad`. Use only what the request needs.

- `gallery` shows local thumbnails and history. `selection NAME` reads the latest click or measurement. Check the piece and view before editing. Picks refer to the displayed mesh and expire after edits. `undo NAME [--revision N]` restores and builds a saved version.
- `import NAME FILE` creates an editable copy. Prefer STEP. STL needs a closed single solid in mm under 20,001 triangles. Keep the original intact.
- For a measured shaft use `fit-test NAME --size MM`. Add `--flat MM` for flat-to-opposite-edge distance or `--slot` for a rectangular opening. Notches 1, 2 and 3 mean snug, sliding and loose. Save `--winner snug|sliding|loose` and apply that fit to the design. For custom geometry, `sample NAME --piece PIECE --bounds X Y Z DX DY DZ` crops the printed STEP in mm. Inspect the sample. Each test print needs approval.
- Recheck the request independently. Inspect stress points, tool access, insertion, support removal and waste. For straight assembly use `review NAME --move PIECE --axis z` to sample removal. Use `--axis=-x` for negative X. Check rotating or flexible joints separately.
- `layers NAME` opens the current sliced file. Inspect layers, supports, brim and infill before approval. `configure --spool-price 24 --spool-grams 1000 --currency USD` saves a local example rate. Use the user's actual numbers.
- On request, run `monitor --name NAME` in the background and relay progress or alerts. Omit the name for a manual job. Never restart automatically.
- For failures, inspect the photo, part orientation, slice and history. Separate visible evidence from possible causes. Run `diagnose NAME SYMPTOM` with tight, loose, warp, snap, sag, stringing, detached or shift. Change one thing, rebuild, compare and offer a small test. Never claim certainty from a photo.
