"""Build one part file: run make(), check every part, export print files, render views."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path

import build123d as bd

from . import checks, printer
from .mesh import Mesh
from .render import OVERHANG, PALETTE, THIN, Item, render


class BuildError(Exception):
    pass


@dataclass
class Result:
    name: str
    out_dir: Path
    params: dict
    parts: dict[str, checks.PartCheck] = field(default_factory=dict)
    files: list[Path] = field(default_factory=list)
    images: list[Path] = field(default_factory=list)
    clashes: list[tuple[str, str, float]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    assembled: bool = False
    poses: dict = field(default_factory=dict)
    process: dict = field(default_factory=dict)
    finish: str = "standard"

    @property
    def ok(self) -> bool:
        return not self.warnings and all(not p.warnings for p in self.parts.values())


def load_module(path: Path, overrides: dict[str, str]):
    spec = importlib.util.spec_from_file_location(f"part_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    tree = ast.parse(path.read_text(encoding="utf8"), str(path))
    remaining = dict(overrides)
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if len(targets) != 1 or not isinstance(targets[0], ast.Name):
            continue
        key = targets[0].id
        if key.isupper() and key in remaining:
            raw = remaining.pop(key)
            try:
                value = ast.literal_eval(raw)
            except (ValueError, SyntaxError):
                value = raw
            node.value = ast.parse(repr(value), mode="eval").body
    if remaining:
        raise BuildError(f"Unknown parameter: {', '.join(remaining)}")
    sys.path.insert(0, str(path.parent))
    try:
        exec(compile(ast.fix_missing_locations(tree), str(path), "exec"), module.__dict__)
    finally:
        sys.path.remove(str(path.parent))
    if not callable(getattr(module, "make", None)):
        raise BuildError(f"{path.name} has no make() function")
    return module


def params_of(module) -> dict:
    """The part's parameters: UPPERCASE constants assigned at the top of its own file."""
    tree = ast.parse(Path(module.__file__).read_text())
    names = [
        t.id
        for node in tree.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for t in (node.targets if isinstance(node, ast.Assign) else [node.target])
        if isinstance(t, ast.Name) and t.id.isupper() and not t.id.startswith("_")
    ]
    return {k: getattr(module, k) for k in names if hasattr(module, k)}


def as_parts(result, default_name: str) -> dict:
    if isinstance(result, dict):
        parts = dict(result)
    elif isinstance(result, (list, tuple)):
        parts = {f"{default_name}-{i + 1}": p for i, p in enumerate(result)}
    else:
        parts = {default_name: result}
    for name, part in parts.items():
        if hasattr(part, "part") and not isinstance(part, bd.Shape):  # a BuildPart context
            part = part.part
        if not isinstance(part, bd.Shape):
            raise BuildError(f"part '{name}' is a {type(part).__name__}, not a build123d shape")
        parts[name] = part
    return parts


def on_plate(part):
    """Move a part so it is centered on the origin in X and Y with its lowest point at z = 0."""
    bb = part.bounding_box()
    return part.moved(bd.Location((-bb.center().X, -bb.center().Y, -bb.min.Z)))


def build(
    path: Path,
    overrides: dict[str, str] | None = None,
    images: bool = True,
    destination: Path | None = None,
    settings=None,
) -> Result:
    from . import planning

    path = path.resolve()
    source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    if settings is None:
        settings = planning.preferences(path)
    if "PRINT" in (overrides or {}):
        raise BuildError("Use the individual print flags instead of --set PRINT.")
    try:
        module = load_module(path, overrides or {})
    except Exception as exc:
        raise BuildError(_short_traceback(exc, path)) from None
    name = path.stem
    from .library import output

    out_dir = destination or output(path)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = Result(name, out_dir, params_of(module), finish=settings.get("finish", "standard"))
    if "PRINT" in result.params:
        result.params["PRINT"] = settings
    (out_dir / "pending.json").unlink(missing_ok=True)
    (out_dir / (name + ".gcode.3mf")).unlink(missing_ok=True)

    try:
        made = module.make()
    except Exception as exc:  # noqa: BLE001
        raise BuildError("make() failed:\n" + _short_traceback(exc, path)) from None
    raw = as_parts(made, name)
    if not raw:
        raise BuildError("make() returned no parts")
    if isinstance(settings.get("down"), dict) and set(settings["down"]) - set(raw):
        raise BuildError("Bed face refers to a missing piece.")
    multiple = len(raw) > 1

    flat_top = False
    items, cursor = [], 0.0
    for i, (part_name, part) in enumerate(raw.items()):
        if not isinstance(part_name, str) or any(ch in part_name for ch in "/\\"):
            raise BuildError("Give each piece a simple name.")
        if not part.solids():
            raise BuildError(f"{part_name} needs a solid.")
        oriented, pose = planning.orientation(part, Mesh.of(part), settings, part_name)
        result.poses[part_name] = pose
        if pose["contact_mm2"] < 0.5:
            result.warnings.append(f"{part_name}: no stable flat base. Add a flat or reorient.")
        placed = on_plate(oriented)
        mesh = Mesh.of(placed)
        if not multiple and result.finish != "standard":
            flat_top = planning.broad_top(mesh)
        check = checks.check_part(part_name, placed, mesh)
        result.parts[part_name] = check

        stem = f"{name}-{part_name}" if multiple else name
        for suffix, export in ((".stl", bd.export_stl), (".step", bd.export_step)):
            target = out_dir / f"{stem}{suffix}"
            if suffix == ".stl" and result.finish != "standard":
                export(placed, str(target), angular_tolerance=0.06 if result.finish == "smooth" else 0.04)
            else:
                export(placed, str(target))
            result.files.append(target)

        # Lay parts side by side for the picture.
        shift = cursor - mesh.verts[:, 0].min() if len(mesh.verts) else 0
        cursor += check.size[0] + 10
        mesh.verts = mesh.verts + [shift, 0, 0]
        items.append(
            Item(mesh, PALETTE[i % len(PALETTE)], {OVERHANG: check.overhang_mask, THIN: check.thin_mask})
        )

    result.process = planning.process(settings, result.parts, result.poses, flat_top=flat_top)
    if images:
        sizes = "   ".join(
            f"{n} {c.size[0]:.1f} x {c.size[1]:.1f} x {c.size[2]:.1f} mm" for n, c in result.parts.items()
        )
        legend = (
            f"As printed on {printer.name}, 10 mm grid.   Red: overhang > {printer.max_overhang_deg:g}°.   "
            f"Orange: wall < {printer.min_wall:g} mm."
        )
        result.images.append(render(items, out_dir / "views.png", f"{name}:   {sizes}", legend))

    asm_items = []
    assemble = getattr(module, "assemble", None)
    if callable(assemble):
        try:
            assembled = as_parts(assemble(raw), name)
        except Exception as exc:  # noqa: BLE001
            raise BuildError("assemble() failed:\n" + _short_traceback(exc, path)) from None
        result.assembled = True
        if set(assembled) != set(raw):
            raise BuildError("assemble() must return all original piece names.")
        try:
            result.clashes = checks.interference(assembled)
        except ValueError as exc:
            raise BuildError(str(exc)) from None
        for a, b, vol in result.clashes:
            result.warnings.append(f"assembled, {a} and {b} overlap by {vol:.2f} mm³: they will not fit")
        if images:
            asm_items = [
                Item(Mesh.of(p), PALETTE[i % len(PALETTE)]) for i, p in enumerate(assembled.values())
            ]
            result.images.append(
                render(
                    asm_items,
                    out_dir / "assembly.png",
                    f"{name}: assembled",
                    "How the parts go together.",
                    grid=False,
                )
            )

    if images:
        from .preview import write

        write(result, items, asm_items, list(assembled) if asm_items else [])
    if not overrides:
        from .library import snapshot

        snapshot(path, result)
    # Only clear obsolete generated exports named in the last report.
    old = out_dir / "report.json"
    if old.exists() and images:
        try:
            previous = json.loads(old.read_text())
            for rel in previous.get("files", []) + previous.get("images", []):
                f = printer.ROOT / rel
                if (
                    f.parent == out_dir
                    and f not in result.files + result.images
                    and f.suffix in {".stl", ".step", ".png"}
                ):
                    f.unlink(missing_ok=True)
        except (ValueError, TypeError, AttributeError):
            pass
    replay = None
    if images:
        replay = dict(
            stamp=(out_dir / "preview.html").stat().st_mtime_ns,
            source=source_hash,
            overrides=overrides or {},
            settings=settings,
        )
    _write_report(result, replay)
    return result


def _short_traceback(exc: Exception, path: Path) -> str:
    frames = traceback.extract_tb(exc.__traceback__)
    mine = [f for f in frames if Path(f.filename).resolve() == path]
    lines = [f"  {path.name}:{f.lineno}: {f.line}" for f in mine[-3:]]
    return "\n".join(lines + [f"  {type(exc).__name__}: {exc}"])


def _write_report(result: Result, replay) -> None:
    report = {
        "part_file": result.name,
        "preview": replay,
        "printer": printer.profile_id,
        "material": printer.material,
        "orientations": result.poses,
        "finish": result.finish,
        "process": result.process,
        "params": {k: v for k, v in result.params.items()},
        "parts": {n: c.as_dict() for n, c in result.parts.items()},
        "assembly_clashes": [{"a": a, "b": b, "overlap_mm3": round(v, 3)} for a, b, v in result.clashes],
        "warnings": result.warnings,
        "files": [str(f.relative_to(printer.ROOT)) for f in result.files],
        "images": [str(f.relative_to(printer.ROOT)) for f in result.images],
    }
    (result.out_dir / "report.json").write_text(json.dumps(report, indent=2, default=str))


def summary(result: Result) -> str:
    rel = lambda p: str(p.relative_to(printer.ROOT))  # noqa: E731
    lines = [f"{result.name}  ({printer.name}, {printer.material})"]
    if result.params:
        lines.append("  params: " + ", ".join(f"{k}={v!r}" for k, v in result.params.items()))
    width = max(len(n) for n in result.parts)
    for n, c in result.parts.items():
        thin = f"thinnest wall {c.thinnest_mm:.2f} mm" if c.thinnest_mm is not None else "walls OK"
        lines.append(
            f"  {n:<{width}}  {c.size[0]:.1f} x {c.size[1]:.1f} x {c.size[2]:.1f} mm  "
            f"{c.volume_cm3:.1f} cm³ (~{c.grams:.0f} g solid)  "
            f"{'fits' if c.fits else 'TOO BIG'}  overhang {c.overhang_mm2:.0f} mm²  {thin}"
        )
    for n, pose in result.poses.items():
        lines.append(
            f"  {n}: {pose['down']} down, {pose['yaw']}° turn, {pose['contact_mm2']} mm² bed contact"
        )
    p = result.process
    lines.append(
        f"  {p['layer_height']} mm layers, {p['wall_loops']} walls, {p['sparse_infill_density']} infill, "
        f"supports {'on' if p['enable_support'] == '1' else 'off'}, brim {p['brim_type']}"
    )
    if result.finish != "standard":
        lines.append(f"  {result.finish} finish, outer walls {p['outer_wall_speed']} mm/s, rear seam")
    if "ironing_type" in p:
        lines.append("  ironing: " + ("topmost surface" if p["ironing_type"] == "topmost" else "off"))
    if result.assembled:
        lines.append("  assembly: " + ("parts overlap" if result.clashes else "no overlaps"))
    warnings = [f"{n}: {w}" for n, c in result.parts.items() for w in c.warnings] + result.warnings
    lines.append("  " + ("WARNINGS:" if warnings else "checks: all passed"))
    lines += [f"    - {w}" for w in warnings]
    lines.append("  print files: " + ", ".join(rel(f) for f in result.files if f.suffix == ".stl"))
    if result.images:
        lines.append("  rotate: " + rel(result.out_dir / "preview.html"))
        lines.append("  images: " + ", ".join(rel(f) for f in result.images))
    return "\n".join(lines)
