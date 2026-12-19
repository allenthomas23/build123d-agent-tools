"""Slice STL files into a ready-to-print .gcode.3mf with the Bambu Studio command line.

Bambu Studio only accepts complete preset files on the command line, but its
system and user presets inherit from one another. This module finds the
presets by name, merges each one's inheritance chain into one file, and runs
the slicer with them.
"""

from __future__ import annotations

import difflib
import json
import os
import platform
import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import printer

FLATPAK_ID = "com.bambulab.BambuStudio"


class SlicerError(Exception):
    pass


# ---------------------------------------------------------------- finding Bambu Studio


@dataclass
class Studio:
    command: list[str]      # how to run it, e.g. ["/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"]
    resources: Path | None  # the install's resources folder (bundled profiles and certificates)
    data_dir: Path | None   # the user's settings folder (updated profiles and saved presets)

    @property
    def ca_file(self) -> Path | None:
        """Bambu Lab's CA certificates, which printers' TLS certificates are signed with."""
        if self.resources and (self.resources / "cert" / "printer.cer").is_file():
            return self.resources / "cert" / "printer.cer"
        return None


def find_studio() -> Studio:
    """Locate Bambu Studio: local.toml's [slicer] path, $BAMBU_STUDIO, PATH, then the usual install places."""
    configured = printer.slicer.get("path") or os.environ.get("BAMBU_STUDIO")
    candidates: list[Path] = []
    if configured:
        candidates.append(Path(configured).expanduser())
    for name in ("bambu-studio", "BambuStudio", "bambustudio"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    system = platform.system()
    if system == "Darwin":
        for apps in (Path("/Applications"), Path.home() / "Applications"):
            candidates.append(apps / "BambuStudio.app" / "Contents" / "MacOS" / "BambuStudio")
    elif system == "Windows":
        for base in filter(None, (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA"))):
            for folder in ("Bambu Studio", "BambuStudio", r"Programs\Bambu Studio"):
                candidates.append(Path(base) / folder / "bambu-studio.exe")

    for exe in candidates:
        if exe.suffix == ".app":
            exe = exe / "Contents" / "MacOS" / "BambuStudio"
        if exe.is_file():
            exe = exe.resolve()
            return Studio([str(exe)], _resources_for(exe), _data_dir(flatpak=False))

    if system == "Linux" and shutil.which("flatpak"):
        ok = subprocess.run(["flatpak", "info", FLATPAK_ID], capture_output=True).returncode == 0
        if ok:
            return Studio(["flatpak", "run", "--filesystem=host", FLATPAK_ID], None, _data_dir(flatpak=True))

    where = "local.toml ([slicer] path)" if not configured else f"{configured} (not found)"
    raise SlicerError(
        "Bambu Studio isn't installed where I looked. Install it from bambulab.com, "
        f"or set its location in {where}."
    )


def _resources_for(exe: Path) -> Path | None:
    for folder in (exe.parent.parent / "Resources", exe.parent / "resources", exe.parent.parent / "resources",
                   exe.parent.parent / "share" / "BambuStudio"):
        if (folder / "profiles").is_dir():
            return folder
    return None


def _data_dir(flatpak: bool) -> Path | None:
    home = Path.home()
    system = platform.system()
    if system == "Darwin":
        options = [home / "Library" / "Application Support" / "BambuStudio"]
    elif system == "Windows":
        options = [Path(os.environ.get("APPDATA", home / "AppData" / "Roaming")) / "BambuStudio"]
    else:
        options = [home / ".config" / "BambuStudio"]
        if flatpak:
            options.insert(0, home / ".var" / "app" / FLATPAK_ID / "config" / "BambuStudio")
    return next((p for p in options if p.is_dir()), None)


# ---------------------------------------------------------------- presets

KINDS = ("machine", "process", "filament")
_ID_KEY = {"machine": "printer_settings_id", "process": "print_settings_id", "filament": "filament_settings_id"}


class Presets:
    """Every Bambu Studio preset on this computer, by type and name."""

    def __init__(self, studio: Studio):
        self.system: dict[tuple[str, str], dict] = {}
        self.user: dict[tuple[str, str], dict] = {}
        roots = []
        if studio.resources:
            roots.append(studio.resources / "profiles")
        if studio.data_dir:
            roots.append(studio.data_dir / "system")  # profile updates downloaded by the app: newer, so loaded last
        if printer.slicer.get("profiles_dir"):
            roots.append(Path(printer.slicer["profiles_dir"]).expanduser())
        vendor = printer.slicer.get("vendor", "BBL")  # other vendors reuse base preset names, so load one
        for root in roots:
            for kind in KINDS:
                for f in (root / vendor / kind).glob("**/*.json"):
                    self._add(self.system, kind, f)
        if studio.data_dir:
            for kind in KINDS:
                for f in (studio.data_dir / "user").glob(f"*/{kind}/**/*.json"):
                    self._add(self.user, kind, f)
        if not self.system:
            raise SlicerError(
                f"Found Bambu Studio but not its {vendor} printer profiles. Set [slicer] profiles_dir in "
                f"local.toml to the folder that holds {vendor}/ (inside the Bambu Studio install)."
            )

    @staticmethod
    def _add(table, kind, path: Path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict) and data.get("name"):
            table[(kind, data["name"])] = data

    def names(self, kind: str, contains: str = "") -> list[str]:
        """Presets someone can pick (not internal base presets)."""
        found = {n for (k, n), d in {**self.system, **self.user}.items()
                 if k == kind and d.get("instantiation", "true") != "false" and contains.lower() in n.lower()}
        return sorted(found)

    def resolve(self, kind: str, name: str) -> dict:
        """The preset with its whole inheritance chain merged in, ready for --load-settings."""
        is_user = (kind, name) in self.user
        merged = self._merge(kind, name, set())
        system_name = name if not is_user else self._system_ancestor(kind, name)
        for key in ("inherits", "include", "instantiation", "setting_id", "base_id", "user_id", "updated_time"):
            merged.pop(key, None)
        merged["name"] = name
        merged["from"] = "User"
        # The CLI checks process/printer compatibility through `inherits`, which must name a system preset.
        merged["inherits"] = system_name
        merged.pop(_ID_KEY[kind], None)
        return merged

    def _lookup(self, kind, name) -> dict:
        data = self.user.get((kind, name)) or self.system.get((kind, name))
        if data is None:
            close = difflib.get_close_matches(name, self.names(kind), n=5, cutoff=0.6)
            hint = f" Similar: {'; '.join(close)}" if close else ""
            raise SlicerError(f"No {kind} preset named '{name}'.{hint}")
        return data

    def _merge(self, kind, name, seen: set) -> dict:
        if name in seen:
            raise SlicerError(f"{kind} preset '{name}' inherits from itself")
        seen = seen | {name}
        data = self._lookup(kind, name)
        merged: dict = {}
        if data.get("inherits"):
            merged.update(self._merge(kind, data["inherits"], seen))
        for template in data.get("include", []) or []:
            merged.update(self._merge(kind, template, seen))
        merged.update(data)
        return merged

    def _system_ancestor(self, kind, name) -> str:
        current = name
        while (kind, current) in self.user:
            parent = self.user[(kind, current)].get("inherits")
            if not parent:
                break
            current = parent
        return current


# ---------------------------------------------------------------- slicing


@dataclass
class SliceResult:
    path: Path
    plates: int
    print_minutes: float
    filament_g: float
    supports: bool
    presets: dict[str, str]
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        h, m = divmod(round(self.print_minutes), 60)
        time = f"{h} h {m} min" if h else f"{m} min"
        lines = [
            f"sliced: {self.path.relative_to(printer.ROOT)}",
            f"  {time}, {self.filament_g:.0f} g of filament, {self.plates} plate{'s' if self.plates != 1 else ''}"
            + (", uses supports" if self.supports else ""),
            "  presets: " + " | ".join(self.presets[k] for k in ("machine", "process", "filament")),
            f"  bed: {self.presets['bed_type']}",
        ]
        lines += [f"  WARNING: {w}" for w in self.warnings]
        return "\n".join(lines)


def slice_files(stls: list[Path], out_dir: Path, name: str) -> SliceResult:
    studio = find_studio()
    presets = Presets(studio)
    chosen = {k: printer.slicer.get(k) for k in KINDS}
    missing = [k for k, v in chosen.items() if not v]
    if missing:
        raise SlicerError(f"No {', '.join(missing)} preset set. Add it under [slicer] in local.toml or the printer profile.")

    out_dir = out_dir.resolve()
    work = out_dir / "slice"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    files = {}
    for kind in KINDS:
        files[kind] = work / f"{kind}.json"
        files[kind].write_text(json.dumps(presets.resolve(kind, chosen[kind]), indent=1))
    machine = json.loads(files["machine"].read_text())
    bed_type = printer.slicer.get("bed_type") or machine.get("default_bed_type") or "Textured PEI Plate"

    target = f"{name}.gcode.3mf"
    cmd = [
        *studio.command,
        "--debug", "1",
        "--curr-bed-type", bed_type,
        "--arrange", "1",                # lay the parts out on the plate; their orientation is kept
        "--load-settings", f"{files['machine']};{files['process']}",
        "--load-filaments", str(files["filament"]),
        "--slice", "0",
        "--outputdir", str(work),        # --export-3mf is a file name inside --outputdir
        "--export-3mf", target,
        *[str(p.resolve()) for p in stls],
    ]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=900, cwd=work)  # it writes result.json to the cwd
    (work / "slicer.log").write_text(run.stdout + run.stderr)

    result_file = work / "result.json"
    report = json.loads(result_file.read_text()) if result_file.is_file() else {}
    if report.get("return_code", run.returncode) != 0 or not (work / target).is_file():
        message = report.get("error_string") or f"exit code {run.returncode}"
        raise SlicerError(f"Bambu Studio couldn't slice it: {message} (log: {(work / 'slicer.log').relative_to(printer.ROOT)})")

    final = out_dir / target
    shutil.move(str(work / target), final)
    for leftover in work.glob("plate_*.gcode"):
        leftover.unlink()

    plates = report.get("sliced_plates", [])
    minutes = sum(p.get("total_predication", 0) for p in plates) / 60
    grams = sum(f.get("total_used_g", 0) for p in plates for f in p.get("filaments", []))
    warnings = [p["warning_message"] for p in plates if p.get("warning_message")]
    supports, outside = _plate_flags(final)
    if outside:
        warnings.append("part of the model is outside the printable area")
    if len(plates) > 1:
        warnings.append(f"the parts need {len(plates)} plates; `cad print` sends plate 1 only")
    return SliceResult(final, max(1, len(plates)), minutes, grams, supports, {**chosen, "bed_type": bed_type}, warnings)


def _plate_flags(path: Path) -> tuple[bool, bool]:
    """(supports used, anything outside the plate), from the sliced file's metadata."""
    try:
        info = zipfile.ZipFile(path).read("Metadata/slice_info.config").decode()
    except (KeyError, zipfile.BadZipFile):
        return False, False
    return '"support_used" value="true"' in info, '"outside" value="true"' in info
