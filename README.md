# build123d agent tools

Describe a part in plain English and an AI agent designs it for your 3D printer, and can slice and start the print too. You never touch CAD software.

The agent writes the part as a short [build123d](https://github.com/gumyr/build123d) Python script. One command then builds it, checks that it will print (does it fit the printer, are there unsupported overhangs or walls too thin to print, do the parts fit together), renders pictures from six angles, and saves an STL for your slicer. The agent looks at those pictures and fixes problems before showing you the result.

```
You: "I need a hook for my headphones that screws under my desk"
  → agent writes parts/headphone_hook.py
  → uv run cad build parts/headphone_hook.py
  → checks + views.png + headphone_hook.stl
  → agent looks at the picture, fixes problems, shows you
You: "make the hook wider"  → it changes one number and rebuilds
```

## Set up (once, by someone comfortable with a terminal)

1. **Install uv**, which manages Python for this project:
   - macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   - Windows (PowerShell): `powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`
2. **Get this folder** onto the computer: clone it, or use it as a GitHub template.
3. **Install and check**, from inside the folder:
   ```bash
   uv sync
   uv run cad check-env
   ```
   `check-env` prints the printer profile and renders a test image to `out/_check/views.png`.
4. **Pick the printer.** The repository comes with a profile for the Bambu Lab A1 mini in `printers/`. For another printer, copy that file and change the numbers. Your own choice goes in `local.toml` (see below) as `profile = "<file name>"`, so it doesn't change the repository for everyone else.
5. **Install an AI coding agent** and open this folder in it. The Claude desktop app (its Code tab) is the friendliest. Claude Code reads `CLAUDE.md` automatically, and other agents read `AGENTS.md`. `.claude/settings.json` lets the agent run `cad` commands without asking permission each time.
6. **Calibrate:** ask the agent to build `parts/examples/clearance_test.py`, print it, and tell the agent how each peg fits. It adjusts the printer profile so later parts fit right the first time.

## Slicing and printing from the agent (optional, Bambu Lab printers)

The agent can also slice a part and send it to the printer, so the whole job happens in the conversation. It always tells you the print time and filament and waits for your yes before it starts anything.

- **Slicing** needs [Bambu Studio](https://bambulab.com/download/studio) installed. `cad slice` finds it on its own (macOS, Windows, Linux and Flatpak) and uses the presets in the printer profile: printer, process (layer height), filament and plate. To use your own saved Bambu Studio presets or a different plate, set them under `[slicer]` in `local.toml`.
- **Printing** sends the sliced file over your local network. On the printer's screen, open the network settings and turn on **LAN Only** mode and then **Developer Mode**. This disconnects the printer from Bambu's cloud: the Bambu Handy app stops working, but Bambu Studio keeps working over the network. The printer needs an SD card in it.
- Then run this once in a terminal and type in the printer's IP address, serial number and access code (all shown on its screen):
  ```bash
  uv run cad setup-printer
  ```
  It saves them to `local.toml`, which is gitignored, so your access code stays on your computer, and it tests the connection. `uv run cad status` checks it again any time.

`local.toml` holds everything specific to your computer and printer, and overrides `cad.toml`. `local.example.toml` lists every setting.

Bambu Lab doesn't publish its local network protocol. The printing code follows the community's documentation and the Home Assistant Bambu Lab integration. It has been tested against a simulated printer, not yet against real hardware.

## Use it (anyone)

Open the folder in the agent and describe what you want, the way you'd describe it to a friend who's good at making things:

- "A stand that holds my phone at an angle on my desk. The phone is 78 mm wide and 9 mm thick with its case."
- "A replacement knob for my oven. The shaft is 6 mm round with one flat side."
- "A box for 20 AA batteries with a lid that pushes on."
- "Make it 10 mm taller" / "the lid is too tight" / "add my name on the side"

Measurements of the things a part fits onto matter more than anything else. A $15 pair of digital calipers pays for itself.

The finished files are in `out/<part name>/`. Drag the `.stl` into your slicer, or ask the agent to open it.

## What's in here

| Path | What it is |
|---|---|
| `AGENTS.md` / `CLAUDE.md` | Rules the agent follows: workflow, design-for-printing rules, how to talk to you |
| `cad.toml` | Project defaults: printer profile and filament |
| `local.example.toml` | Template for `local.toml`: your printer, slicer presets and network details (gitignored) |
| `printers/` | Printer profiles: build volume, wall and overhang limits, clearances, default slicer presets |
| `parts/` | Your designs, one Python file each. `parts/examples/` has working references. |
| `cadkit/` | The tooling behind `uv run cad`: checks, rendering, export, `fit` (sizes for fits, screws, nuts and heat-set inserts), slicing and sending prints |
| `docs/BUILD123D_NOTES.md` | build123d lessons the agent adds to as it learns them |
| `out/` | Build output (STL, STEP, images, report). Generated, not committed. |

## Limits

Code-based CAD is great at functional parts: brackets, boxes, mounts, organizers, adapters, replacement parts, anything with holes, threads or measured fits. It's poor at organic shapes such as figurines, faces and animals. For those, look on Printables or Thingiverse, or use an image-to-3D tool.
