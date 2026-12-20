# build123d agent tools

Open this folder in Codex or Claude Code. Describe what you need, add a photo if useful, and give measurements for anything it must fit.

> Make a stand for my phone. It's 78 mm wide and 9 mm thick with the case. Show me as you go.

A desktop preview opens after the first build. Drag to rotate, Shift-drag to move, scroll to zoom and press Space to switch assembly views. Click a face to select it. **Reset View** or **0** restores the starting angle and zoom. D toggles dimensions and M toggles measurement mode. Use [ and ] for revisions, L for latest and P for the sliced preview. Each project stays in `designs/<name>/`. Open `files/preview.html` anytime. The STL and editable STEP files are beside it.

Try “Show my designs”, “Widen this hole”, “Test the fit first” or “Return to the previous version”. You can also attach a STEP file, a simple closed STL or a photo of a failed print.

## First time

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and download a fresh copy of this repo. Install and open [Bambu Studio](https://bambulab.com/download/studio).
2. Open the folder in your local coding agent and say **“Set me up and show me the clearance test.”** You can design without a printer.
3. When ready, finish the printer's own setup and calibration. Load filament, fit the plate and insert a microSD card. Ask **“Help me print the clearance test.”**

## Printing

Keep your printer online and sign in to Bambu Studio with the account you use for Bambu Handy. No network changes or printer access code needed.

Tell the agent how you’ll use the part and what filament is loaded. It assumes PLA unless configured otherwise and chooses the orientation, finish, strength settings, supports and brim.

Click **Prepare to Print** in the desktop preview or ask **“Get this ready to print.”** The agent checks the design, estimates time and material, and opens the sliced file in Bambu Studio. Check the printer, filament and clear plate, then confirm the print in Studio. Watch the first layer. You can follow progress in Bambu Handy.

For other printers, open the STL in your own slicer and choose the matching printer profile.

Share the GitHub link. Designs, calibration and local settings stay on your computer. Only run trusted part scripts.
