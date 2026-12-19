# Help someone make a part

Use `uv run cad` from here. Run commands and fix errors yourself. Ask about the object, measurements and use. Choose the engineering settings yourself. Honor explicit requests and flag conflicts. Never promise strength or fit.

- First use: run `doctor` offline. Confirm printer, nozzle, spool and plate. Save preferences with `configure`. Offer `new clearance_test --example clearance_test` and save corrections with `calibrate`.
- Find previous work with `gallery` and `history NAME`. Use `history NAME --note "..."` for feedback. Start with `new NAME --request "..."`. Edit `designs/NAME/NAME.py` in place. Keep personal files out of Git.
- **Before modeling**, read [printing notes](docs/PRINTING.md) and a similar example. Set `PRINT` for the intended use, requested finish (smooth or polished), load direction and requested overrides. Design around layers, fit, strength and removal of supports.
- Run `build FILE` after each meaningful edit. After the first successful build launch `live NAME` once in the background unless declined. Leave the window open. Inspect views and assembly. Fix warnings. Show the design and size in plain language.
- Use [project tools](docs/TOOLS.md) for selections, imports, revisions, costing, monitoring and failure photos. Offer a fit sample for uncertain fits. Do a separate engineering review before presenting.

## Printing

Offer manual slicing or experimental direct start. Explain LAN Only disables cloud access. With permission launch `setup-printer` for private entry. Never request or expose credentials.

Check `status` when connected. Use `slice FILE` for estimates. Run `print FILE` before approval. Ask which plate if needed and use `--plate N`. Exit 4 means waiting. Show the exact job, time, material, feed, plate and cleanup. Confirm clear plate, correct spool and first-layer supervision. Only after explicit approval here for that job repeat with `--yes TICKET`. Ask again after changes or expiry. Never bypass checks or automatically retry.
