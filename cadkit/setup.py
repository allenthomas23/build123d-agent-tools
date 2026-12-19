"""Personal settings and interactive OS credential storage."""

import ipaddress
import math
import os
import platform
import re
import subprocess

import tomlkit

from . import printer

SERVICE = "build123d-agent-tools"


def credential(serial, value=None):
    import keyring
    from keyring.errors import KeyringError

    store = keyring.get_keyring()
    if type(store).__module__ == "keyring.backends.chainer":
        store = store.backends[0]
    if type(store).__module__ not in {
        "keyring.backends.macOS",
        "keyring.backends.Windows",
        "keyring.backends.SecretService",
        "keyring.backends.kwallet",
        "keyring.backends.libsecret",
    }:
        raise ValueError("Unlock your system keychain or use the slicer to print manually.")
    try:
        if value is not None:
            store.set_password(SERVICE, serial, value)
        else:
            return store.get_password(SERVICE, serial)
    except KeyringError:
        raise ValueError("Can't access the system keychain. Unlock it or print manually.") from None


def update(path, section, values):
    doc = tomlkit.parse(path.read_text(encoding="utf8")) if path.exists() else tomlkit.document()
    table = doc if not section else doc.setdefault(section, {})
    for key, value in values.items():
        if value is None:
            table.pop(key, None)
        else:
            table[key] = value
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".toml.tmp")
    temp.write_text(tomlkit.dumps(doc), encoding="utf8")
    os.replace(temp, path)


def configure(args):
    values = {}
    if args.spool_price is not None:
        if not all(
            math.isfinite(x) and x > 0 for x in (args.spool_price, args.spool_grams)
        ) or not re.fullmatch("[A-Za-z]{3}", args.currency):
            raise ValueError("Use a positive price and spool weight, plus a three-letter currency.")
        update(
            printer.LOCAL_PATH,
            "cost",
            dict(price=args.spool_price, grams=args.spool_grams, currency=args.currency.upper()),
        )
    if args.preset and not args.material:
        raise ValueError("Choose the material for this preset.")
    if args.profile:
        if args.profile not in [p.stem for p in (printer.ROOT / "printers").glob("*.toml")]:
            raise ValueError("Choose an installed printer profile.")
        values["profile"] = args.profile
    if args.material:
        values["material"] = args.material.upper()
    if args.volume:
        if not all(0 < x <= 5000 for x in args.volume):
            raise ValueError("Use the printer's width, depth and height in mm.")
        values.update(profile="custom", volume=args.volume)
    if args.engine:
        values["engine"] = args.engine
    if values:
        update(printer.LOCAL_PATH, None, values)
    if args.preset:
        update(printer.LOCAL_PATH, "slicer", {"filament": None})
        update(
            printer.LOCAL_PATH,
            "filaments_" + values.get("profile", printer.profile_id),
            {values["material"]: args.preset},
        )
    options = {k: v for k, v in {"bed_type": args.bed, "process": args.process}.items() if v}
    if options:
        update(printer.LOCAL_PATH, "slicer", options)
    if args.ams is not None:
        update(
            printer.LOCAL_PATH, "printer", {"use_ams": args.ams > 0, "ams_mapping": [max(0, args.ams - 1)]}
        )
    print("Preferences saved on this computer. Run cad printer to check.")
    return 0


def calibrate(args):
    values = {
        k: getattr(args, k)
        for k in (*printer.clearance, "compensation")
        if getattr(args, k, None) is not None
    }
    if not values or not all(math.isfinite(v) and 0 <= v <= 2 for v in values.values()):
        raise ValueError("Supply a clearance or compensation between 0 and 2 mm.")
    update(printer.calibration_path, printer.calibration_key, values)
    print("Saved for", printer.calibration_key)
    return 0


def ask(label, secret=False):
    if platform.system() == "Darwin":
        # Only static prompts reach the command line. Capture answers privately.
        script = f'display dialog "{label}" default answer "" with title "Connect your printer"'
        if secret:
            script += " with hidden answer"
        result = subprocess.run(
            ["osascript", "-e", script, "-e", "text returned of result"], capture_output=True, text=True
        )
        if result.returncode:
            raise ValueError("Setup cancelled. You can still export files.")
        return result.stdout.strip()
    try:
        import tkinter as tk
        from tkinter.simpledialog import askstring

        root = tk.Tk()
        root.withdraw()
        try:
            answer = askstring("Connect your printer", label, parent=root, show="*" if secret else "")
        finally:
            root.destroy()
        if answer is None:
            raise ValueError("Setup cancelled.")
        return answer.strip()
    except (ImportError, RuntimeError):
        raise ValueError("No desktop dialog available. Run cad setup-printer --terminal yourself.") from None


def setup(args):
    import getpass
    import sys
    from . import bambu_lan as lan
    from .slicer import find_studio

    if printer.profile_id not in {"bambu-a1-mini", "bambu-a1"} or printer.engine != "bambu":
        raise ValueError("Direct connection requires Bambu Studio and an A1 series profile.")
    ca = find_studio().ca_file
    if not ca:
        raise ValueError("Install Bambu Studio with its printer certificates first.")
    if args.terminal and not sys.stdin.isatty():
        raise ValueError("Run terminal setup yourself in a private terminal.")

    def field(label, secret=False):
        if args.terminal:
            return (getpass.getpass if secret else input)(label + " ").strip()
        return ask(label, secret)

    ip = str(ipaddress.IPv4Address(field("Printer IP address from Network settings")))
    serial = field("Printer serial number from Device settings").upper()
    if not re.fullmatch("[A-Z0-9]{8,32}", serial):
        raise ValueError("Check the serial number on the printer.")
    code = field("Printer access code (saved in your system keychain)", True)
    if not code:
        raise ValueError("Enter the access code shown on the printer.")
    conn = lan.Connection(ip, serial, code, ca)
    state = lan.status(conn)
    if not state.get("gcode_state"):
        raise ValueError("Printer did not return its state. Check LAN and Developer Mode.")
    credential(serial, code)
    update(
        printer.LOCAL_PATH,
        "printer",
        dict(ip=ip, serial=serial, access_code=None, profile=printer.profile_id, verify_tls=None),
    )
    print("Connected.", lan.describe(state))
