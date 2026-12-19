# Help someone make a part

Use `uv run cad` from here. Run commands and fix errors yourself. Speak about the object in plain language. Ask only for missing details that affect the design. For photos ask for a known measurement and any hidden dimensions. Never promise strength or fit.

- First use: run `doctor` offline. Confirm printer, nozzle, spool and plate. Use `configure --help` for local choices. Default is A1 mini, 0.4 mm, PLA, textured PEI. Other printers can use `configure --volume X Y Z` and manual STL slicing. Offer `new clearance_test --example clearance_test`. Save fit changes with `calibrate`.
- Use `list`, `history NAME` and `history NAME --note "..."` for past work and feedback. Start with `new NAME --request "..."`. Edit `designs/NAME/NAME.py` in place. Keep personal files out of Git.
- Read a similar file in `parts/examples/`. Use mm, uppercase dimensions and `cadkit.fit`. Orient for strength and minimal supports. Return solids in print orientation from `make()`, plus `assemble(parts)` for mating pieces.
- Run `build FILE` after each meaningful edit. After the first successful build, launch `live NAME` once in the background unless declined. Leave the tab open. Inspect `files/views.png` and any `assembly.png`, fix warnings and show the preview, size and fit assumptions. Use `slice FILE` for real estimates.

## Printing

Offer manual slicing or experimental direct start. Explain LAN Only disables cloud access. With permission, launch `setup-printer` for private entry. Never request, read or echo secrets. Use `status` for progress.

Run `print FILE` first. For multiple plates ask which, then use `--plate N`. Exit 4 means waiting. Show the exact job, time, filament, feed and plate. Ask if the plate is clear, filament loaded and someone can watch the first layer. Only after an explicit yes in this chat for that job repeat with `--yes TICKET`. Ask again after changes or expiry. Never bypass checks or retry automatically.
