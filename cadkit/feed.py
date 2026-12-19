"""Normalize the selected A1 feed. Reported filament can be manually configured."""

from . import printer


def selected(state):
    if printer.connection.get("use_ams"):
        mapping = printer.connection.get("ams_mapping", [0])
        if len(mapping) != 1 or type(mapping[0]) is not int or not 0 <= mapping[0] < 4:
            raise ValueError("Choose a single AMS Lite slot from 1 to 4.")
        slot = mapping[0]
        label = f"AMS slot {slot + 1}"
        ams = state.get("ams") or {}
        unit = next((a for a in ams.get("ams", []) if str(a.get("id", "0")) == "0"), {})
        tray = next((t for t in unit.get("tray", []) if str(t.get("id")) == str(slot)), {})
        mask = ams.get("tray_exist_bits")
        if mask is not None and not (int(str(mask), 16) & (1 << slot)):
            return dict(source=label, material="EMPTY", preset="")
    else:
        label = "External spool"
        tray = state.get("vt_tray") or {}
    material = str(tray.get("tray_type") or "").strip().upper()
    if material in ("UNKNOWN", "NONE", "-"):
        material = ""
    return dict(source=label, material=material, preset=str(tray.get("tray_info_idx") or ""))


def describe(feed):
    return feed["source"] + " reports " + (feed["material"] or "no material information")


def require(feed, expected):
    reported = feed["material"]
    if reported and reported != expected:
        raise ValueError(f"{describe(feed)}. Load {expected} or change the selected feed before printing.")


def choose(state, settings):
    from .planning import requested_material

    feed = selected(state)
    reported = feed["material"]
    requested = requested_material(settings)
    if requested or reported not in {"PLA", "PETG"} or printer.material not in {"PLA", "PETG"}:
        require(feed, printer.material)
    elif reported:
        printer.select_material(reported)
    if not reported:
        print("Printer did not identify the material. Confirm the spool label before approving.")
    else:
        print(describe(feed))
    if printer.material == "TPU" and printer.connection.get("use_ams"):
        raise ValueError("Use the external feed for this flexible filament.")
    # Do not substitute a high-flow or specialty preset for a generic spool.
    if (
        reported
        and "filament" not in printer.LOCAL.get("slicer", {})
        and reported not in printer.LOCAL.get("filaments_" + printer.profile_id, {})
        and reported not in printer.LOCAL.get("slicer", {}).get("filaments", {})
    ):
        preset = printer.slicer.get("filament", "")
        known = {"PLA": "GFA00", "PETG": "GFG02", "TPU": "GFU01"}
        if reported in known and feed["preset"] != known[reported] and " @BBL " in preset:
            printer.slicer["filament"] = "Generic " + reported + " @BBL " + preset.split(" @BBL ")[-1]
    return feed


def check(state, previous):
    current = selected(state)
    require(current, printer.material)
    if previous != current:
        raise ValueError("Filament information changed. Prepare the job and confirm the spool again.")
