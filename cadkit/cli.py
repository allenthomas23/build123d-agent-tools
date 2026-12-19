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
        p.add_argument("--set", dest="overrides", action="append", default=[], metavar="NAME=VALUE",
                       help="override a parameter for this run only (repeatable)")
        p.add_argument("--printer", help="printer profile in printers/ (default: local.toml, then cad.toml)")
        p.add_argument("--material", help="filament (default: local.toml, then cad.toml)")

    b = sub.add_parser("build", help="run a part file: check it, export STL/STEP, render views")
    build_options(b)
    b.add_argument("--no-images", action="store_true", help="skip rendering")
    b.add_argument("--open", action="store_true", help="open the STL files in the slicer afterwards")

    sl = sub.add_parser("slice", help="build a part, then slice it with Bambu Studio into a .gcode.3mf")
    build_options(sl)

    pr = sub.add_parser("print", help="build, slice and send a part to the printer (needs --yes to start)")
    build_options(pr)
    pr.add_argument("--yes", action="store_true", help="start the print; only after the user has said yes to it")

    sub.add_parser("status", help="show what the printer is doing")
    sub.add_parser("setup-printer", help="enter the printer's network details into local.toml (interactive)")

    n = sub.add_parser("new", help="start a new part file from the template")
    n.add_argument("name", help="file name, e.g. phone_stand")
    n.add_argument("--request", default="", help="the user's request, in their words")

    sub.add_parser("list", help="list part files")
    sub.add_parser("printer", help="show the active printer profile")
    sub.add_parser("check-env", help="check the install and that rendering works")

    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    if getattr(args, "printer", None):
        os.environ["CAD_PRINTER"] = args.printer
    if getattr(args, "material", None):
        os.environ["CAD_MATERIAL"] = args.material

    try:
        return {"build": cmd_build, "new": cmd_new, "list": cmd_list, "printer": cmd_printer,
                "check-env": cmd_check_env, "slice": cmd_slice, "print": cmd_print, "status": cmd_status,
                "setup-printer": cmd_setup_printer}[args.command](args)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - slicer and printer errors carry a plain-language message
        from .bambu_lan import PrinterError
        from .slicer import SlicerError

        if isinstance(exc, (SlicerError, PrinterError)):
            print(f"error: {exc}", file=sys.stderr)
            return 1
        raise


def _build(args, images: bool = True):
    """Run a build for any command. Returns (result, exit code); result is None on failure."""
    from . import printer
    from .build import BuildError, build, summary

    path = args.part if args.part.is_absolute() else Path.cwd() / args.part
    if not path.is_file() and (printer.ROOT / args.part).is_file():
        path = printer.ROOT / args.part
    if not path.is_file():
        print(f"error: no part file {args.part}", file=sys.stderr)
        return 2
    overrides = {}
    for item in args.overrides:
        key, sep, value = item.partition("=")
        if not sep:
            print(f"error: --set needs NAME=VALUE, got '{item}'", file=sys.stderr)
            return 2
        overrides[key.strip()] = value.strip()
    try:
        result = build(path, overrides, images=images)
    except BuildError as exc:
        print(f"BUILD FAILED: {exc}", file=sys.stderr)
        return None, 1
    print(summary(result))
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
    sliced = slice_files(stls, result.out_dir, result.name)
    print(sliced.summary())
    return sliced, 3 if (code or sliced.warnings) else 0


def cmd_slice(args) -> int:
    return _slice(args)[1]


def cmd_print(args) -> int:
    from . import bambu_lan, printer
    from .slicer import find_studio

    conn = bambu_lan.Connection.from_config(find_studio().ca_file)  # fail before slicing if not set up
    sliced, code = _slice(args)
    if sliced is None:
        return code
    state = bambu_lan.status(conn)
    print(f"printer {conn.ip}: {bambu_lan.describe(state)}")
    if state.get("gcode_state") in bambu_lan.BUSY_STATES:
        print("error: the printer is busy, so nothing was sent.", file=sys.stderr)
        return 1
    if sliced.plates > 1:
        print("note: only plate 1 will print.")
    if not args.yes:
        print(
            "\nREADY, NOT SENT. Before starting, confirm with the user:\n"
            f"  - the {sliced.presets['bed_type']} is on the printer and clear\n"
            f"  - {printer.material} filament is loaded ({sliced.filament_g:.0f} g needed)\n"
            "  - someone can check the first layer\n"
            "Then run the same command with --yes."
        )
        return 4
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", sliced.path.name)
    remote = bambu_lan.upload(conn, sliced.path, name)
    print(f"uploaded to the printer: {remote}")
    state = bambu_lan.start(conn, remote, sliced.path.name.removesuffix(".gcode.3mf"))
    print(f"STARTED: {bambu_lan.describe(state)}")
    return 0


def cmd_status(args) -> int:
    from . import bambu_lan
    from .slicer import SlicerError, find_studio

    try:
        ca = find_studio().ca_file
    except SlicerError:
        ca = None
    conn = bambu_lan.Connection.from_config(ca)
    print(f"printer {conn.ip} ({conn.serial}): {bambu_lan.describe(bambu_lan.status(conn))}")
    if ca is None:
        print("note: Bambu Studio not found, so the printer's certificate wasn't verified.")
    return 0


def cmd_setup_printer(args) -> int:
    import getpass

    from . import printer

    if not sys.stdin.isatty():
        print("setup-printer asks for the printer's access code, so the user runs it in a terminal:\n"
              "  uv run cad setup-printer", file=sys.stderr)
        return 2
    path = printer.LOCAL_PATH
    if not path.exists():
        path.write_text((printer.ROOT / "local.example.toml").read_text())
        print(f"created {path.name}")
    current = printer.connection
    print("On the printer's screen, turn on LAN Only mode and Developer Mode (Settings > Network).\n"
          "The IP address and access code are shown there; the serial number is under Settings > Device.\n"
          "Press Enter to keep a current value.\n")
    ip = input(f"IP address [{current.get('ip', '')}]: ").strip() or current.get("ip", "")
    serial = input(f"Serial number [{current.get('serial', '')}]: ").strip().upper() or current.get("serial", "")
    code = getpass.getpass("Access code (hidden" + (", Enter keeps the saved one" if current.get("access_code") else "") + "): ").strip()
    code = code or current.get("access_code", "")
    path.write_text(_set_toml_keys(path.read_text(), "printer", {"ip": ip, "serial": serial, "access_code": code}))
    print(f"saved to {path.name}. Testing the connection...")
    from . import bambu_lan
    from .slicer import SlicerError, find_studio

    try:
        ca = find_studio().ca_file
    except SlicerError:
        ca = None
    conn = bambu_lan.Connection(ip, serial, code, ca)
    try:
        print(f"OK: {bambu_lan.describe(bambu_lan.status(conn))}")
    except bambu_lan.PrinterError as exc:
        print(f"Not connected yet: {exc}")
        return 1
    return 0


def _set_toml_keys(text: str, section: str, values: dict[str, str]) -> str:
    """Set string keys inside one [section] of a TOML file, keeping everything else as written."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == f"[{section}]"), None)
    if start is None:
        lines += ["", f"[{section}]"]
        start = len(lines) - 1
    end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
    for key, value in values.items():
        quoted = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
        for i in range(start + 1, end):
            if re.match(rf"\s*#?\s*{key}\s*=", lines[i]):
                lines[i] = f"{key} = {quoted}"
                break
        else:
            lines.insert(start + 1, f"{key} = {quoted}")
            end += 1
    return "\n".join(lines) + "\n"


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
    target = printer.ROOT / "parts" / f"{stem}.py"
    if target.exists():
        print(f"error: {target.relative_to(printer.ROOT)} already exists", file=sys.stderr)
        return 2
    title = stem.replace("_", " ").capitalize() + "."
    target.write_text(TEMPLATE.format(title=title, request=args.request or "(describe the part here)"))
    print(target.relative_to(printer.ROOT))
    return 0


def cmd_list(args) -> int:
    from . import printer

    for f in sorted((printer.ROOT / "parts").rglob("*.py")):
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

    print(f"python {platform.python_version()}, build123d {bd.__version__}, VTK {vtk.vtkVersion.GetVTKVersion()}")
    print(printer.summary())
    test = bd.Box(20, 20, 10) - bd.Cylinder(5, 10)
    out = render([Item(Mesh.of(test), (0.42, 0.62, 0.86))], printer.ROOT / "out" / "_check" / "views.png", "check-env")
    print(f"rendering OK: {out.relative_to(printer.ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
