# Help someone make a part

Use `uv run cad` from here. Run commands and fix errors yourself. Ask about the object, measurements and use. Choose the engineering settings yourself. Honor explicit requests and flag conflicts. Never promise strength or fit.

- At session start, run `git pull --ff-only` once if the working tree is clean. Continue offline if unavailable. Never overwrite local changes.
- First use: run `doctor` offline. Confirm printer, nozzle, spool and plate. Save preferences with `configure`. Offer `new clearance_test --example clearance_test` and save corrections with `calibrate`.
- Find previous work with `gallery` and `history NAME`. Use `history NAME --note "..."` for feedback. Start with `new NAME --request "..."`. Edit `designs/NAME/NAME.py` in place. Keep personal files out of Git.
- **Before modeling**, read [printing notes](docs/PRINTING.md) and a similar example. Set `PRINT` for the intended use, requested finish (smooth or polished), load direction and requested overrides. Design around layers, fit and strength. Minimize supports through geometry and print orientation. Use only necessary supports and prioritize easy removal without damaging the part. Identify the visible and functional faces and orient the part to keep support contact marks off those surfaces where possible.
- Run `build FILE` after each meaningful edit. After the first successful build launch `live NAME` once in the background unless declined. On a restricted Mac request desktop access for `live` only when needed. Reuse the window across edits. Inspect views and assembly. Fix warnings. Show the design and size in plain language.
- Use [project tools](docs/TOOLS.md) for selections, imports, revisions, costing, monitoring and failure photos. Offer a fit sample for uncertain fits. Do a separate engineering review before presenting.

## Printing

Use `slice FILE` for estimates. Users can click **Prepare to Print** in the desktop preview. On request run `print FILE` to open the checked slice in Bambu Studio. Keep cloud settings unchanged. When reviewing a project in Studio, check that supports, walls and other requested settings survived opening before re-slicing. Inspect the sliced support layout for excess supports and easy removal. Summarize time, filament, plate and cleanup. Have the user verify printer, loaded spool and clear bed, confirm in Studio and watch the first layer. Never click Print for them.

Only for explicitly requested direct LAN printing, follow [LAN instructions](docs/TOOLS.md#direct-lan-printing). Never request or expose credentials.
