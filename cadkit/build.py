"""Build one part file: run make(), check every part, export print files, render views."""

from __future__ import annotations

import ast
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

    @property
    def ok(self) -> bool:
        return not self.warnings and all(not p.warnings for p in self.parts.values())


def load_module(path: Path, overrides: dict[str, str]):
    spec = importlib.util.spec_from_file_location(f"part_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
    if not callable(getattr(module, "make", None)):
        raise BuildError(f"{path.name} has no make() function")
    for key, raw in overrides.items():
        if not hasattr(module, key):
            known = ", ".join(params_of(module)) or "none"
            raise BuildError(f"{path.name} has no parameter {key}. Parameters: {known}")
        try:
            value = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            value = raw
        setattr(module, key, value)
    return module


def params_of(module) -> dict:
    """The part's parameters: UPPERCASE constants assigned at the top of its own file."""
    tree = ast.parse(Path(module.__file__).read_text())
    names = [
        t.id for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))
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


def build(path: Path, overrides: dict[str, str] | None = None, images: bool = True) -> Result:
    path = path.resolve()
    module = load_module(path, overrides or {})
    name = path.stem
    out_dir = printer.ROOT / "out" / name
    out_dir.mkdir(parents=True, exist_ok=True)
    result = Result(name, out_dir, params_of(module))

    try:
        made = module.make()
    except Exception as exc:  # noqa: BLE001
        raise BuildError("make() failed:\n" + _short_traceback(exc, path)) from None
    raw = as_parts(made, name)
    multiple = len(raw) > 1

    items, cursor = [], 0.0
    for i, (part_name, part) in enumerate(raw.items()):
        placed = on_plate(part)
        mesh = Mesh.of(placed)
        check = checks.check_part(part_name, placed, mesh)
        result.parts[part_name] = check

        stem = f"{name}-{part_name}" if multiple else name
        for suffix, export in ((".stl", bd.export_stl), (".step", bd.export_step)):
            target = out_dir / f"{stem}{suffix}"
            export(placed, str(target))
            result.files.append(target)

        # Lay parts side by side for the picture.
        shift = cursor - mesh.verts[:, 0].min() if len(mesh.verts) else 0
        cursor += check.size[0] + 10
        mesh.verts = mesh.verts + [shift, 0, 0]
        items.append(Item(mesh, PALETTE[i % len(PALETTE)], {OVERHANG: check.overhang_mask, THIN: check.thin_mask}))

    if images:
        sizes = "   ".join(f"{n} {c.size[0]:.1f} x {c.size[1]:.1f} x {c.size[2]:.1f} mm" for n, c in result.parts.items())
        legend = (
            f"As printed on {printer.name}, 10 mm grid.   Red: overhang > {printer.max_overhang_deg:g}°.   "
            f"Orange: wall < {printer.min_wall:g} mm."
        )
        result.images.append(render(items, out_dir / "views.png", f"{name}:   {sizes}", legend))

    assemble = getattr(module, "assemble", None)
    if callable(assemble):
        try:
            assembled = as_parts(assemble(raw), name)
        except Exception as exc:  # noqa: BLE001
            raise BuildError("assemble() failed:\n" + _short_traceback(exc, path)) from None
        result.assembled = True
        result.clashes = checks.interference(assembled)
        for a, b, vol in result.clashes:
            result.warnings.append(f"assembled, {a} and {b} overlap by {vol:.2f} mm³: they will not fit")
        if images:
            asm_items = [Item(Mesh.of(p), PALETTE[i % len(PALETTE)]) for i, p in enumerate(assembled.values())]
            result.images.append(
                render(asm_items, out_dir / "assembly.png", f"{name}: assembled", "How the parts go together.", grid=False)
            )

    _write_report(result)
    return result


def _short_traceback(exc: Exception, path: Path) -> str:
    frames = traceback.extract_tb(exc.__traceback__)
    mine = [f for f in frames if Path(f.filename).resolve() == path]
    lines = [f"  {path.name}:{f.lineno}: {f.line}" for f in mine[-3:]]
    return "\n".join(lines + [f"  {type(exc).__name__}: {exc}"])


def _write_report(result: Result) -> None:
    report = {
        "part_file": result.name,
        "printer": printer.profile_id,
        "material": printer.material,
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
    if result.assembled:
        lines.append("  assembly: " + ("parts overlap" if result.clashes else "no overlaps"))
    warnings = [f"{n}: {w}" for n, c in result.parts.items() for w in c.warnings] + result.warnings
    lines.append("  " + ("WARNINGS:" if warnings else "checks: all passed"))
    lines += [f"    - {w}" for w in warnings]
    lines.append("  print files: " + ", ".join(rel(f) for f in result.files if f.suffix == ".stl"))
    if result.images:
        lines.append("  images: " + ", ".join(rel(f) for f in result.images))
    return "\n".join(lines)
