"""Local design snapshots, notes and job events."""

import json
import re
from datetime import datetime, timezone

from . import printer


def directory(name):
    if not re.fullmatch(r"[a-z0-9_]+", name):
        raise ValueError("Use letters, numbers and underscores for the design name.")
    return printer.ROOT / "designs" / name


def record(name, event, **details):
    folder = directory(name)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "history.jsonl").open("a", encoding="utf8") as log:
        log.write(
            json.dumps(
                dict(
                    time=datetime.now(timezone.utc).isoformat(),
                    event=event,
                    printer=printer.profile_id,
                    material=printer.material,
                    **details,
                ),
                default=str,
            )
            + "\n"
        )


def snapshot(path, result):
    if path.parent.parent != printer.ROOT / "designs" or path.parent.name != result.name:
        return
    folder = path.parent / "revisions"
    folder.mkdir(exist_ok=True)
    versions = sorted(folder.glob("*.py"))
    source = path.read_bytes()
    if not versions or versions[-1].read_bytes() != source:
        version = len(versions) + 1
        (folder / f"{version:05}.py").write_bytes(source)
        record(result.name, "revision", version=version, params=result.params, passed=result.ok)
    else:
        version = int(versions[-1].stem)
    if result.images:
        import shutil

        dst = folder / f"{version:05}.html"
        if not dst.exists():
            shutil.copyfile(result.out_dir / "preview.html", dst)


def history(args):
    folder = directory(args.name)
    if not (folder / (args.name + ".py")).exists():
        raise ValueError("Unknown design. Try cad list.")
    if args.note:
        record(args.name, "note", text=args.note)
    log = folder / "history.jsonl"
    if log.exists():
        print(log.read_text(encoding="utf8"))


def output(path):
    if path.parent.parent == printer.ROOT / "designs" and path.parent.name == path.stem:
        return path.parent / "files"
    return printer.ROOT / "out" / path.stem
