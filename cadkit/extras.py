"""Local project actions. None of these commands send print jobs."""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path


def register(sub):
    gallery = sub.add_parser("gallery", help="open the local visual library")
    gallery.add_argument("--no-open", action="store_true")
    for name in ("selection", "review", "undo", "layers", "diagnose", "import", "fit-test", "sample"):
        p = sub.add_parser(name)
        p.add_argument("name")
        if name == "undo":
            p.add_argument("--revision", type=int)
        if name == "import":
            p.add_argument("file", type=Path)
        if name == "diagnose":
            p.add_argument("symptom", choices=list(DIAGNOSIS))
        if name == "review":
            p.add_argument("--move", help="piece to test for straight removal")
            p.add_argument("--axis", choices=("x", "y", "z", "-x", "-y", "-z"), default="z")
        if name == "sample":
            p.add_argument("--piece")
            p.add_argument(
                "--bounds", type=float, nargs=6, required=True, metavar=("X", "Y", "Z", "DX", "DY", "DZ")
            )
        if name == "fit-test":
            p.add_argument("--size", type=float)
            p.add_argument("--flat", type=float)
            p.add_argument("--slot", action="store_true")
            p.add_argument("--winner", choices=["snug", "sliding", "loose"])
    watch = sub.add_parser("monitor", help="read-only progress and alerts until this job stops")
    watch.add_argument("--interval", type=int, default=30)
    watch.add_argument("--minutes", type=int, default=720)
    watch.add_argument("--name")
    return {
        k: dispatch
        for k in (
            "gallery",
            "selection",
            "review",
            "undo",
            "layers",
            "diagnose",
            "import",
            "fit-test",
            "sample",
            "monitor",
        )
    }


def open_slice(folder):
    path = folder / "files" / (folder.name + ".gcode.3mf")
    if not path.is_file():
        raise ValueError("Slice this version first.")
    if (folder / (folder.name + ".py")).stat().st_mtime_ns > path.stat().st_mtime_ns:
        raise ValueError("The design changed. Slice it again.")
    open_sliced_file(path)


def open_sliced_file(path):
    """Open the exact slice locally for review. The user sends it from the slicer."""
    from . import printer
    from .slicer import find_studio, SlicerError

    path = path.resolve(strict=True)
    try:
        if printer.engine == "orca":
            from .cli import open_in_slicer

            open_in_slicer([path], "OrcaSlicer")
        else:
            studio = find_studio()
            if sys.platform == "darwin":
                app = Path(studio.command[0]).parent.parent.parent
                if app.suffix == ".app":
                    subprocess.run(["open", "-a", str(app), str(path)], check=True)
                    return
            subprocess.Popen(
                [*studio.command, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
    except (SlicerError, OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Open {path} in your slicer's Preview.") from exc


def cost(grams):
    from . import printer

    settings = printer.LOCAL.get("cost", {})
    if "price" not in settings:
        return ""
    return f"{settings.get('currency', 'USD')} {grams * settings['price'] / settings['grams']:.2f}"


def restore(folder, version):
    from .library import record

    source = folder / (folder.name + ".py")
    versions = sorted((folder / "revisions").glob("[0-9]*.py"))
    if not versions:
        raise ValueError("No saved revisions yet.")
    if version is None:
        target = next((v for v in reversed(versions) if v.read_bytes() != source.read_bytes()), None)
    else:
        target = folder / "revisions" / f"{version:05}.py"
    if not target or not target.is_file():
        raise ValueError("No matching earlier version.")
    if versions[-1].read_bytes() != source.read_bytes():
        backup = folder / "revisions" / f"{int(versions[-1].stem) + 1:05}.py"
        shutil.copyfile(source, backup)
    (folder / "files/pending.json").unlink(missing_ok=True)
    tmp = source.with_suffix(".restore")
    shutil.copyfile(target, tmp)
    tmp.replace(source)
    record(folder.name, "restored", revision=int(target.stem))
    return source


def monitor(args):
    from .library import directory, record
    from . import bambu_lan as lan
    from .slicer import find_studio

    if not 5 <= args.interval <= 600 or not 1 <= args.minutes <= 2880:
        raise ValueError("Use 5–600 seconds between checks and 1–2880 minutes total.")
    if args.name:
        folder = directory(args.name)
        events = [json.loads(s) for s in (folder / "history.jsonl").read_text().splitlines()]
        title = next((e["title"] for e in reversed(events) if e["event"] == "started"), None)
        if not title:
            raise ValueError("No start recorded for this design. Monitor without a name.")
    conn = lan.Connection.from_config(find_studio().ca_file)
    deadline = time.monotonic() + 60 * args.minutes
    while time.monotonic() < deadline:
        state = lan.status(conn)
        current = state.get("gcode_state")
        if args.name and state.get("subtask_name") != title:
            raise ValueError("Cannot match this job to the design. Check the printer screen.")
        print(lan.describe(state), flush=True)
        if current in {"FAILED", "PAUSE"} or state.get("hms") or state.get("print_error"):
            if args.name:
                record(args.name, "alert", state=current)
            print("Check the printer screen. No commands sent.")
            return 3
        if current == "FINISH":
            if args.name:
                record(args.name, "finished", title=title)
            return 0
        if current not in lan.BUSY_STATES:
            print("No active job confirmed.")
            return 1
        time.sleep(min(args.interval, max(0, deadline - time.monotonic())))
    print("Monitoring time elapsed. The printer was left alone.")
    return 3


DIAGNOSIS = {
    "tight": "Measure both mating surfaces. Try a short fit sample before increasing the gap.",
    "loose": "Check the measured gap with a snug sample before reducing clearance.",
    "warp": "Check first-layer contact and the selected plate. Try a broader base or an outer brim.",
    "snap": "Locate the fracture relative to the layers. Reorient the load, round the bend or add a rib.",
    "sag": "Inspect underside spans and supports in Preview. Try a chamfer or change the bed face.",
    "stringing": "Compare strings with travel paths. Check the spool condition and slicer preset.",
    "detached": "Check the first layer, bed contact area and adhesion. Consider a larger flat or brim.",
    "shift": "Compare the shifted layer with the toolpath. Check the printer for obstructions before retrying.",
}


def dispatch(args):
    from .library import directory, record
    from . import parts_io
    from .cli import main

    command = args.command
    if command == "gallery":
        from .gallery import gallery

        return gallery(args.no_open)
    if command == "monitor":
        return monitor(args)
    folder = directory(args.name)
    if command == "import":
        source = parts_io.import_part(args)
    elif command == "fit-test":
        source = parts_io.fit_test(args)
        if source is None:
            return 0
    elif command == "sample":
        source = parts_io.sample(args)
    elif command == "undo":
        source = restore(folder, args.revision)
    elif command == "layers":
        open_slice(folder)
        return 0
    elif command == "selection":
        data = json.loads((folder / "selection.json").read_text())
        if (
            data["preview_stamp"] != (folder / "files/preview.html").stat().st_mtime_ns
            or (folder / (args.name + ".py")).stat().st_mtime_ns > data["preview_stamp"]
        ):
            raise ValueError("This pick is stale. Select the feature again.")
        print(json.dumps(data, indent=2))
        return 0
    else:
        from .review import review

        if command == "diagnose":
            if not (folder / (args.name + ".py")).is_file():
                raise ValueError("Unknown design.")
            record(args.name, "reported problem", symptom=args.symptom)
            print(DIAGNOSIS[args.symptom])
        return review(folder, getattr(args, "move", None), getattr(args, "axis", "z"))
    return main(["build", str(source)])
