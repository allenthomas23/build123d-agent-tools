"""The `cad` command. Run `uv run cad` to list subcommands."""

from __future__ import annotations

import argparse
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

TEMPLATE = '''"""{title}

Request: {request}
"""

from build123d import *

from cadkit import fit, printer

PRINT = {{"use": "everyday"}}  # See docs/PRINTING.md

# Parameters, in mm. Every size the user might want to change lives here.
WIDTH = 40
DEPTH = 30
HEIGHT = 10


def make():
    """Return the part in the orientation it will be printed (flat face down)."""
    with BuildPart() as part:
        Box(WIDTH, DEPTH, HEIGHT, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return part.part
'''


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cad", description="Model 3D-printable parts with build123d.")
    sub = parser.add_subparsers(dest="command")

    def build_options(p):
        p.add_argument("part", type=Path, help="path to a part file, e.g. parts/hook.py")
        p.add_argument(
            "--set",
            dest="overrides",
            action="append",
            default=[],
            metavar="NAME=VALUE",
            help="override a parameter for this run only (repeatable)",
        )
        p.add_argument("--printer", help="printer profile in printers/ (default: local.toml, then cad.toml)")
        from .planning import options

        options(p)
        p.add_argument("--material", help="filament (default: local.toml, then cad.toml)")

    b = sub.add_parser("build", help="run a part file: check it, export STL/STEP, render views")
    build_options(b)
    b.add_argument("--no-images", action="store_true", help="skip rendering")
    b.add_argument("--open", action="store_true", help="open the STL files in the slicer afterwards")

    sl = sub.add_parser("slice", help="build a part, then slice it with Bambu Studio into a .gcode.3mf")
    build_options(sl)

    pr = sub.add_parser("print", help="build, slice and open for confirmation in Bambu Studio")
    build_options(pr)
    pr.add_argument("--lan", action="store_true", help="use optional direct LAN printing instead")
    pr.add_argument("--plate", type=int, metavar="N", help="select one plate for --lan")
    pr.add_argument("--yes", metavar="TICKET", help="start an explicitly approved --lan job")

    sub.add_parser("status", help="check an optional LAN connection")
    sub.add_parser("setup-printer", help="set up optional direct LAN printing").add_argument(
        "--terminal", action="store_true"
    )
    d = sub.add_parser("doctor", help="check design and slicing, optionally printer status")
    d.add_argument("--online", action="store_true", help="also check the configured printer")
    cfg = sub.add_parser("configure", help="save personal preferences")
    group = cfg.add_mutually_exclusive_group()
    group.add_argument("--profile")
    group.add_argument("--volume", nargs=3, type=float, metavar=("X", "Y", "Z"))
    cfg.add_argument("--material")
    cfg.add_argument("--spool-price", type=float)
    cfg.add_argument("--spool-grams", type=float, default=1000)
    cfg.add_argument("--currency", default="USD")
    cfg.add_argument("--preset", help="filament preset for this material")
    cfg.add_argument("--bed", help="exact build plate name")
    cfg.add_argument("--process", help="exact process preset")
    cfg.add_argument("--engine", choices=["bambu", "orca"])
    cfg.add_argument("--ams", type=int, choices=range(5), help="0 external spool, 1-4 AMS slot")
    cal = sub.add_parser("calibrate", help="save fit corrections for this profile, nozzle and material")
    for k in ("press", "snug", "sliding", "loose", "compensation"):
        cal.add_argument("--" + k, type=float)
    live = sub.add_parser("live", help="show each successful build in a desktop window")
    live.add_argument("name")
    live.add_argument("--browser", action="store_true", help="use the browser fallback")
    live.add_argument("--no-open", action="store_true")
    h = sub.add_parser("history", help="show design revisions and feedback")
    h.add_argument("name")
    h.add_argument("--note")

    n = sub.add_parser("new", help="start a new part file from the template")
    n.add_argument("name", help="file name, e.g. phone_stand")
    n.add_argument("--example", help="start with a built-in example by name")
    n.add_argument("--request", default="", help="the user's request, in their words")

    sub.add_parser("list", help="list part files")
    sub.add_parser("printer", help="show the active printer profile")
    sub.add_parser("check-env", help="check the install and that rendering works")

    from .extras import register

    extra_commands = register(sub)
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    if getattr(args, "printer", None):
        os.environ["CAD_PRINTER"] = args.printer

    try:
        from . import setup, library, live

        if args.command in {"build", "print", "slice"}:
            from . import planning, printer

            args.settings = planning.preferences(args.part, args)
            if os.environ.get("CAD_MATERIAL"):
                args.settings.setdefault("material", os.environ["CAD_MATERIAL"])
            material = planning.requested_material(args.settings)
            printer.select_material(material or printer.material)
            printer.layer_height = planning.layer_height(args.settings, printer.PROFILE["layers"]["height"])

        return {
            **extra_commands,
            "live": live.serve,
            "configure": setup.configure,
            "calibrate": setup.calibrate,
            "history": library.history,
            "doctor": cmd_doctor,
            "build": cmd_build,
            "new": cmd_new,
            "list": cmd_list,
            "printer": cmd_printer,
            "check-env": cmd_check_env,
            "slice": cmd_slice,
            "print": cmd_print,
            "status": cmd_status,
            "setup-printer": setup.setup,
        }[args.command](args)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - slicer and printer errors carry a plain-language message
        from .bambu_lan import PrinterError
        from .slicer import SlicerError

        if isinstance(exc, (SlicerError, PrinterError, ValueError, OSError, subprocess.TimeoutExpired)):
            print(f"error: {exc}", file=sys.stderr)
            return 1
        raise


def _build(args, images: bool = True):
    """Run a build for any command. Returns (result, exit code); result is None on failure."""
    from . import printer

    path = args.part if args.part.is_absolute() else Path.cwd() / args.part
    if not path.is_file() and (printer.ROOT / args.part).is_file():
        path = printer.ROOT / args.part
    if not path.is_file():
        print(f"error: no part file {args.part}", file=sys.stderr)
        return None, 2
    overrides = {}
    for item in args.overrides:
        key, sep, value = item.partition("=")
        if not sep:
            print(f"error: --set needs NAME=VALUE, got '{item}'", file=sys.stderr)
            return None, 2
        overrides[key.strip()] = value.strip()
    from .library import output

    target = output(path.resolve())

    def update(message):
        if target.name == "files" and images:
            (target.parent / ".status").write_text(message, encoding="utf8")

    update("Building…")
    try:
        from .build import build, summary

        result = build(path, overrides, images=images, settings=args.settings)
        update("Updated" if result.ok else "Updated · Check warnings")
    except Exception as exc:
        update("Build failed · Showing last successful preview")
        print(f"BUILD FAILED: {exc}", file=sys.stderr)
        return None, 1
    print(summary(result))
    from .review import checklist
    import json

    for finding in checklist(json.loads((result.out_dir / "report.json").read_text())):
        print("Review:", finding)
    return result, 0 if result.ok else 3


def cmd_build(args) -> int:
    from . import printer

    result, code = _build(args, images=not args.no_images)
    if result is not None and args.open:
        open_in_slicer([f for f in result.files if f.suffix == ".stl"], printer.open_with)
    return code


def _slice(args):
    from .slicer import slice_files

    result, code = _build(args)
    if result is None:
        return None, code
    stls = [f for f in result.files if f.suffix == ".stl"]

    def notify(label):
        if result.out_dir.name == "files":
            (result.out_dir.parent / ".status").write_text(label, encoding="utf8")

    notify("Slicing…")
    try:
        sliced = slice_files(stls, result.out_dir, result.name, result.process)
    except Exception:
        notify("Slicing failed · Model still available")
        raise
    if code and not result.warnings and not sliced.warnings:
        from .planning import supported

        if supported(result, sliced):
            print("Support paths found for the flagged piece. Check removal access in the slicer.")
            code = 0
    notify("Check print warnings" if code or sliced.warnings else "Sliced")
    print(sliced.summary())
    return sliced, 3 if (code or sliced.warnings) else 0


def cmd_slice(args) -> int:
    return _slice(args)[1]


def cmd_print(args):
    if args.lan:
        from .jobs import print_job

        return print_job(args, _slice)

    if args.yes is not None or args.plate is not None:
        raise ValueError("--yes and --plate require --lan. Normally you confirm the plate in Studio.")
    from . import printer
    from .extras import open_sliced_file

    sliced, code = _slice(args)
    if code or not sliced or sliced.warnings:
        print("Fix the build or slicing issues before printing. Nothing sent.")
        return code or 3
    open_sliced_file(sliced.path)
    app = "OrcaSlicer" if printer.engine == "orca" else "Bambu Studio"
    print(f"Ready for review in {app}. Nothing sent.")
    if sliced.plates > 1:
        print("Select one plate at a time. Clear the bed between prints.")
    print(
        f"Check {printer.name}, {printer.material} and the clear {sliced.presets['bed_type']}. "
        f"Confirm the print in {app} and watch the first layer."
    )
    return 0


def cmd_status(args):
    from . import bambu_lan as lan
    from .slicer import find_studio

    conn = lan.Connection.from_config(find_studio().ca_file)
    state = lan.status(conn)
    if not state.get("gcode_state"):
        raise ValueError("No printer status. Check the printer screen.")
    from . import feed

    print(lan.describe(state))
    print(feed.describe(feed.selected(state)))
    return 0


def cmd_doctor(args):
    from . import printer
    from .slicer import SlicerError, find_studio
    from .build import build
    from .slicer import slice_files
    import tempfile

    cmd_check_env(args)
    with tempfile.TemporaryDirectory(dir=printer.ROOT / "out") as scratch:
        path = Path(scratch) / "sample.py"
        path.write_text(TEMPLATE.format(title="Test", request="Fit test"))
        part = build(path, images=False, destination=Path(scratch))
        if not part.ok:
            raise ValueError("Test block doesn't fit. Check printer dimensions.")
        print("CAD export OK")
        try:
            result = slice_files([f for f in part.files if f.suffix == ".stl"], Path(scratch), "doctor")
            print("Slice test:", result.plates, "plate(s)", *result.warnings)
            if result.warnings:
                return 3
        except SlicerError as exc:
            print("Design ready. Slicing unavailable.", exc)
            return 3
    if not printer.LOCAL:
        print("First use: confirm these printer defaults before printing.")
    if args.online:
        if printer.engine == "bambu" and not find_studio().ca_file:
            raise ValueError("LAN status needs Bambu Studio printer certificates.")
        return cmd_status(args)
    print("Printer not contacted. Use cad print FILE to review the slice in your slicer.")
    return 0


def open_in_slicer(files: list[Path], slicer: str | None) -> None:
    system = platform.system()
    names = [str(f) for f in files]
    if system == "Darwin":
        subprocess.run(["open", *(["-a", slicer] if slicer else []), *names], check=False)
    elif system == "Windows":
        for f in names:
            os.startfile(f)  # noqa: S606 - opens with the user's default app for .stl
    else:
        for f in names:
            subprocess.run(["xdg-open", f], check=False)


def cmd_new(args) -> int:
    from . import printer

    stem = re.sub(r"[^a-z0-9_]+", "_", args.name.lower().removesuffix(".py")).strip("_")
    from .library import directory

    target = directory(stem) / f"{stem}.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        print(f"error: {target.relative_to(printer.ROOT)} already exists", file=sys.stderr)
        return 2
    title = stem.replace("_", " ").capitalize() + "."
    request = args.request.replace(chr(92), "/").replace(chr(34), "'")
    source = TEMPLATE.format(title=title, request=request or "(describe the part here)")
    if args.example:
        examples = {p.stem: p for p in (printer.ROOT / "parts/examples").glob("*.py")}
        if args.example not in examples:
            raise ValueError("Choose an example from cad list.")
        source = examples[args.example].read_text(encoding="utf8")
    target.write_text(source, encoding="utf8")
    print(target.relative_to(printer.ROOT))
    return 0


def cmd_list(args) -> int:
    from . import printer

    files = list((printer.ROOT / "parts").rglob("*.py"))
    files.extend((printer.ROOT / "designs").glob("*/*.py"))
    for f in sorted(files):
        if f.name.startswith("_"):
            continue
        doc = f.read_text().split('"""')
        first = doc[1].strip().splitlines()[0] if len(doc) > 2 else ""
        print(f"{str(f.relative_to(printer.ROOT)):<40} {first}")
    return 0


def cmd_printer(args) -> int:
    from . import printer

    print(printer.summary())
    return 0


def cmd_check_env(args) -> int:
    import build123d as bd
    import vtk

    from . import printer
    from .mesh import Mesh
    from .render import Item, render

    print(
        f"python {platform.python_version()}, build123d {bd.__version__}, VTK {vtk.vtkVersion.GetVTKVersion()}"
    )
    print(printer.summary())
    test = bd.Box(20, 20, 10) - bd.Cylinder(5, 10)
    out = render(
        [Item(Mesh.of(test), (0.42, 0.62, 0.86))], printer.ROOT / "out" / "_check" / "views.png", "check-env"
    )
    print(f"rendering OK: {out.relative_to(printer.ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
