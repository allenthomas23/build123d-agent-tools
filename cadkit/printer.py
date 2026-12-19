"""The active printer profile and project settings.

Loaded once on import, from the repository root:
  cad.toml                  project defaults (committed)
  local.toml                this computer's own setup: which printer you own, slicer presets,
                            the printer's network address (gitignored; see local.example.toml)
  printers/<printer>.toml   design limits and default slicer presets for that printer
CAD_PRINTER and CAD_MATERIAL override both files for one run
(the `cad build --printer/--material` flags set them).

    from cadkit import printer
    printer.build_volume     # (180, 180, 180) on an A1 mini
    printer.min_wall         # 0.84
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path


def find_root(start: Path | None = None) -> Path:
    """The repository root: the nearest folder above `start` holding cad.toml."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / "cad.toml").is_file():
            return folder
    package_root = Path(__file__).resolve().parent.parent
    if (package_root / "cad.toml").is_file():
        return package_root
    raise FileNotFoundError("No cad.toml found in this folder or any folder above it.")


ROOT = find_root()
CONFIG: dict = tomllib.loads((ROOT / "cad.toml").read_text())
LOCAL_PATH = ROOT / "local.toml"
LOCAL: dict = tomllib.loads(LOCAL_PATH.read_text()) if LOCAL_PATH.is_file() else {}

if "printer" in LOCAL:
    LOCAL["printer"].pop("access_code", None)
profile_id: str = os.environ.get("CAD_PRINTER") or LOCAL.get("profile") or CONFIG["printer"]
_profile_path = ROOT / "printers" / ("bambu-a1-mini.toml" if profile_id == "custom" else f"{profile_id}.toml")
if not _profile_path.is_file():
    available = ", ".join(sorted(p.stem for p in (ROOT / "printers").glob("*.toml")))
    raise FileNotFoundError(f"No printer profile '{profile_id}'. Available: {available}")
PROFILE: dict = tomllib.loads(_profile_path.read_text())

name: str = PROFILE["name"]
notes: str = PROFILE.get("notes", "")

_bv = PROFILE["build_volume"]
build_volume: tuple[float, float, float] = (_bv["x"], _bv["y"], _bv["z"])
if profile_id == "custom":
    name = "Custom FDM printer"
    build_volume = tuple(LOCAL["volume"])
    notes = "Generic 0.4 mm nozzle defaults. Check your slicer before printing."
    PROFILE.pop("slicer", None)
    PROFILE.pop("lan", None)
margin: float = _bv.get("margin", 0)

nozzle: float = PROFILE["nozzle"]["diameter"]
line_width: float = PROFILE["nozzle"]["line_width"]
layer_height: float = PROFILE["layers"]["height"]

_limits = PROFILE["limits"]
min_wall: float = _limits["min_wall"]
recommended_wall: float = _limits["recommended_wall"]
min_feature: float = _limits["min_feature"]
max_overhang_deg: float = _limits["max_overhang_deg"]
max_bridge: float = _limits["max_bridge"]
max_unsupported_hole_d: float = _limits.get("max_unsupported_hole_d", 8)
min_text_height: float = _limits["min_text_height"]

clearance: dict[str, float] = dict(PROFILE["clearance"])
hole_compensation: float = PROFILE["holes"]["compensation"]

material: str = os.environ.get("CAD_MATERIAL") or LOCAL.get("material") or CONFIG.get("material", "PLA")
material = material.upper()
engine = LOCAL.get("engine", "bambu")
calibration_path = ROOT / "local/calibration.toml"
# Bambu Studio presets for `cad slice`: the profile's defaults, then local.toml's [slicer].
_slicer_defaults = {k: v for k, v in PROFILE.get("slicer", {}).items() if k != "filaments"}
_filaments: dict = {
    **PROFILE.get("slicer", {}).get("filaments", {}),
    **LOCAL.get("slicer", {}).get("filaments", {}),
}
slicer: dict = {**_slicer_defaults, **{k: v for k, v in LOCAL.get("slicer", {}).items() if k != "filaments"}}
_filaments.update(LOCAL.get("filaments_" + profile_id, {}))


def select_material(value):
    """Apply calibration and preset together before constructing any geometry."""
    global material, density, calibration_key, hole_compensation
    material = value.strip().upper()
    density = CONFIG.get("materials", {}).get(material, 1.24)
    calibration_key = f"{profile_id}-{nozzle:g}-{material}"
    adjustments = {}
    if calibration_path.exists():
        adjustments = tomllib.loads(calibration_path.read_text()).get(calibration_key, {})
    clearance.update(PROFILE["clearance"])
    clearance.update({k: v for k, v in adjustments.items() if k in clearance})
    hole_compensation = adjustments.get("compensation", PROFILE["holes"]["compensation"])
    if "filament" not in LOCAL.get("slicer", {}):
        slicer.pop("filament", None)
        if material in _filaments:
            slicer["filament"] = _filaments[material]


select_material(material)

# The printer on the network, for `cad print --lan` and `cad status` (local.toml's [printer]).
connection: dict = dict(LOCAL.get("printer", {}))

# macOS app that `cad build --open` opens STL files in.
open_with: str | None = LOCAL.get("open_with") or CONFIG.get("open_with")


def summary() -> str:
    x, y, z = build_volume
    gaps = ", ".join(f"{k} {v}" for k, v in clearance.items())
    return (
        f"{name} ({profile_id}), {material}\n"
        f"  build volume {x:g} x {y:g} x {z:g} mm (keep {margin:g} mm from the edges)\n"
        f"  nozzle {nozzle:g} mm, layer {layer_height:g} mm\n"
        f"  walls: min {min_wall:g} mm, recommended {recommended_wall:g} mm\n"
        f"  overhang max {max_overhang_deg:g} deg, bridge max {max_bridge:g} mm, "
        f"sideways holes up to {max_unsupported_hole_d:g} mm need no support\n"
        f"  clearance per side (mm): {gaps}; hole compensation +{hole_compensation:g} mm"
        + (f"\n  notes: {notes}" if notes else "")
    )
