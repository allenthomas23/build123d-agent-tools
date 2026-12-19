# build123d agent tools

Open this folder in Codex or Claude Code. Describe what you need, add a photo if useful, and give measurements for anything it must fit.

> Make a stand for my phone. It's 78 mm wide and 9 mm thick with the case. Show me as you go.

A desktop preview opens after the first build. Drag to rotate, Shift-drag to move, scroll to zoom and press Space to switch assembly views. Click a feature to select it or two points to measure. D toggles dimensions. Use [ and ] for revisions, L for latest and P for the sliced preview. Each project stays in `designs/<name>/`. Open `files/preview.html` anytime. The STL and editable STEP files are beside it.

Try “Show my designs”, “Widen this hole”, “Test the fit first” or “Return to the previous version”. You can also attach a STEP file, a simple closed STL or a photo of a failed print.

## First time

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and download a fresh copy of this repo. For slicing, install and open [Bambu Studio](https://bambulab.com/download/studio).
2. Open the folder in your local coding agent and say **“Set me up and show me the clearance test.”** You can design without a printer.
3. When ready, finish the printer's own setup and calibration. Load filament, fit the plate and insert a microSD card. Ask **“Help me print the clearance test.”**

## Printing

Tell the agent how the part will be used. It chooses orientation, layers, walls, infill, supports and brim. You can specify any of these. PLA is the starting default. Direct printing checks the selected spool when reported. Verify the label before approving. Tell the agent your spool price and weight for a filament cost estimate. Ask it to monitor an active print while the session stays open.

For the simplest first print, open the STL files in your slicer, check the printer and filament, and print there. Any printer with an STL slicer can use this route.

Direct start is experimental for the A1 mini and A1 with a 0.4 mm nozzle. It has only been tested in simulation. On a trusted network, enable [LAN Only and Developer Mode](https://blog.bambulab.com/updates-and-third-party-integration-with-bambu-connect/). This disconnects cloud features including Handy. Enter the printer details in the private prompts, never in chat. Your system keychain holds the code.

Check the design, plate and material before saying yes. Watch the first layer. If the printer doesn't respond, check its screen before trying again.

Share the Git repo, not a zip of your working folder. Designs, calibration and local settings are ignored by Git. Only run trusted part scripts.
