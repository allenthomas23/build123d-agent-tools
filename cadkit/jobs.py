"""Approve a specific local slice once. Never rebuild in the send step."""

import hashlib
import json
import math
import secrets
import time

from . import printer, feed as feeds, bambu_lan as lan
from .library import record, output
from .slicer import find_studio


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inputs(args):
    source = args.part.resolve()
    files = {source, printer.ROOT / "cad.toml", printer.calibration_path}
    for folder in (source.parent, printer.ROOT / "cadkit", printer.ROOT / "parts"):
        files.update(folder.glob("*.py"))
    files.update(source.parent.glob("original.*"))
    return dict(
        source=str(source),
        hashes={str(f): digest(f.read_bytes()) for f in files if f.exists()},
        material=printer.material,
        profile=printer.PROFILE,
        presets=printer.slicer,
        target=digest(json.dumps(printer.connection, sort_keys=True).encode()),
        overrides=args.overrides,
        settings=getattr(args, "settings", {}),
        plate=args.plate,
    )


def ticket(job):
    return digest(json.dumps(job, sort_keys=True).encode())[:24]


def print_job(args, slice_part):
    if printer.engine != "bambu" or printer.profile_id not in {"bambu-a1-mini", "bambu-a1"}:
        raise lan.PrinterError("Use the slicer to print this configuration manually.")
    if not args.part.is_file():
        raise ValueError("Design file missing.")
    name = args.part.stem
    folder = output(args.part.resolve())
    pending = folder / "pending.json"
    artifact = folder / (name + ".gcode.3mf")
    if args.yes and not pending.exists():
        raise ValueError("No pending print. Prepare it again.")
    conn = lan.Connection.from_config(find_studio().ca_file)
    state = lan.status(conn)
    lan.ready(state)
    selected = feeds.choose(state, getattr(args, "settings", {"use": "everyday"}))
    if args.yes:
        job = json.loads(pending.read_text())
        data = artifact.read_bytes()
        if (
            args.yes != ticket(job)
            or not 0 <= time.time() - job["created"] < 1800
            or job["inputs"] != inputs(args)
            or job["file"] != digest(data)
        ):
            raise ValueError("Approval expired or the design, settings or slice changed. Ask again.")
        feeds.check(state, job["feed"])
        # Only one process can claim this pending job.
        claimed = folder / (args.yes + ".claimed")
        pending.rename(claimed)
        if ticket(json.loads(claimed.read_text())) != args.yes:
            raise ValueError("A different job was prepared. Ask again.")
        claimed.unlink()
        title = "cad_" + args.yes[:12]
        remote = lan.upload(conn, data, title + ".gcode.3mf")
        record(name, "start requested", plate=job["plate"], file=job["file"], title=title)
        state = lan.start(conn, remote, title, plate=job["plate"]["index"], expected_feed=selected)
        record(name, "started", title=title)
        print("STARTED", lan.describe(state))
        return 0

    pending.unlink(missing_ok=True)
    before = inputs(args)
    sliced, code = slice_part(args)
    if code or not sliced or sliced.warnings:
        raise ValueError("Print blocked. Resolve the build and slicing warnings first.")
    if sliced.plates > 1 and not args.plate:
        raise ValueError("Choose one plate with --plate. Clear the bed and approve each separately.")
    index = 1 if args.plate is None else args.plate
    if not 1 <= index <= sliced.plates:
        raise ValueError("That plate does not exist.")
    plate = sliced.details[index - 1]
    if before != inputs(args):
        raise ValueError("Settings changed while slicing. Prepare again.")
    job = dict(
        created=time.time(),
        nonce=secrets.token_hex(12),
        inputs=before,
        feed=selected,
        plate=plate,
        file=digest(artifact.read_bytes()),
    )
    state = lan.status(conn)
    lan.ready(state)
    feeds.check(state, selected)
    pending.write_text(json.dumps(job))
    feed = (
        "AMS slot " + str(printer.connection.get("ams_mapping", [0])[0] + 1)
        if printer.connection.get("use_ams")
        else "external spool"
    )
    from .extras import cost

    if cost(plate["grams"]):
        print("Estimated filament cost for this plate:", cost(plate["grams"]))
    print(
        f"READY, NOT SENT. {printer.name}, plate {index}: {plate['objects']}. "
        f"{math.ceil(plate['minutes'])} min, {math.ceil(plate['grams'])} g {printer.material}, {feed}. "
        f"Supports: {plate['supports']}. Brim: {plate.get('brim', False)}. Confirm {sliced.presets['bed_type']} is clear, "
        "the specified filament is loaded and someone will watch the first layer."
    )
    print(f"Only after approval repeat this command with --yes {ticket(job)} (expires in 30 minutes).")
    return 4
