"""Design intent and user overrides. Read only literal settings before any part code runs."""

from __future__ import annotations

import ast
import math
from pathlib import Path

USES = ("everyday", "strong", "detail", "prototype", "outdoor", "flexible", "fit")
FINISHES = ("standard", "smooth", "polished")
IRONING = ("auto", "on", "off")
FACES = ("auto", "keep", "bottom", "top", "left", "right", "front", "back")
KEYS = (
    "use",
    "finish",
    "ironing",
    "material",
    "down",
    "load_axis",
    "supports",
    "brim",
    "walls",
    "infill",
    "layer",
    "support_type",
)


def options(parser):
    parser.add_argument("--use", choices=USES, help="design intent")
    parser.add_argument("--finish", choices=FINISHES, help="surface finish independent of use")
    parser.add_argument("--ironing", choices=IRONING, help="smooth the topmost flat surface")
    parser.add_argument("--down", choices=FACES, help="face on the bed, in model coordinates")
    parser.add_argument("--load-axis", choices=("x", "y", "z"), help="keep this axis parallel to layers")
    parser.add_argument("--supports", choices=("auto", "on", "off"))
    parser.add_argument("--support-type", choices=("tree", "normal"))
    parser.add_argument("--brim", choices=("auto", "on", "off"))
    parser.add_argument("--walls", type=int)
    parser.add_argument("--infill", type=int, help="percent")
    parser.add_argument("--layer", type=float, help="mm")


def preferences(path: Path, args=None):
    settings = {}
    if path.is_file():
        try:
            tree = ast.parse(path.read_text(encoding="utf8"))
        except SyntaxError as exc:
            raise ValueError(f"{path.name}:{exc.lineno}: {exc.msg}") from None
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "PRINT" for t in node.targets
            ):
                settings = ast.literal_eval(node.value)
    if not isinstance(settings, dict) or set(settings) - set(KEYS):
        raise ValueError("PRINT needs a dictionary of supported print settings. See cad build --help.")
    settings.update({k: getattr(args, k) for k in KEYS if getattr(args, k, None) is not None})
    settings.setdefault("use", "everyday")
    values = dict(
        use=USES,
        finish=FINISHES,
        ironing=IRONING,
        load_axis=("x", "y", "z"),
        supports=("auto", "on", "off"),
        brim=("auto", "on", "off"),
        support_type=("tree", "normal"),
    )
    for key, choices in values.items():
        if key in settings and settings[key] not in choices:
            raise ValueError(f"Choose {key} from {choices}.")
    for key, low, high in (("walls", 1, 20), ("infill", 0, 100)):
        if key in settings and (type(settings[key]) is not int or not low <= settings[key] <= high):
            raise ValueError(f"{key} must be a whole number from {low} to {high}.")
    if "layer" in settings and (
        type(settings["layer"]) not in (int, float) or not 0.08 <= settings["layer"] <= 0.28
    ):
        raise ValueError("Use a layer height of 0.08 to 0.28 mm with the 0.4 mm nozzle.")
    face = settings.get("down", "auto")
    if any(d not in FACES for d in (face.values() if isinstance(face, dict) else [face])):
        raise ValueError(f"Unknown bed face. Choose from {FACES}.")
    if "material" in settings and (
        not isinstance(settings["material"], str) or not settings["material"].strip()
    ):
        raise ValueError("Choose a filament name.")
    return settings


def requested_material(settings):
    return settings.get("material") or {"outdoor": "PETG", "flexible": "TPU"}.get(settings["use"])


def layer_height(settings, default):
    if settings.get("finish") in ("smooth", "polished"):
        return settings.get("layer", 0.12 if settings["finish"] == "smooth" else 0.08)
    return settings.get(
        "layer", {"detail": 0.12, "prototype": 0.24, "fit": 0.16}.get(settings["use"], default)
    )


def broad_top(mesh):
    """Look for a broad horizontal top, excluding thin rims and small details."""
    height = mesh.verts[:, 2].max()
    top = (mesh.face_normals[:, 2] > 0.99999) & (mesh.centroids[:, 2] > height - 0.01)
    x, y = mesh.verts[:, :2].max(axis=0) - mesh.verts[:, :2].min(axis=0)
    return bool(mesh.areas[top].sum() >= max(100, 0.4 * x * y))


def process(settings, parts, poses, *, flat_top=False):
    from . import printer

    purpose = settings["use"]
    walls, infill = {
        "strong": (4, 30),
        "outdoor": (4, 25),
        "detail": (3, 12),
        "prototype": (2, 10),
        "flexible": (2, 15),
        "fit": (3, 20),
    }.get(purpose, (2, 15))
    needs_support = any(c.overhang_mm2 > 1 for c in parts.values())
    support = settings.get("supports", "auto")
    enable = needs_support if support == "auto" else support == "on"
    brim = settings.get("brim", "auto")
    unstable = any(p["brim"] for p in poses.values())
    brim_type = {"on": "outer_only", "off": "no_brim", "auto": "outer_only" if unstable else "auto_brim"}[
        brim
    ]
    layer = layer_height(settings, printer.layer_height)
    result = dict(
        layer_height=str(layer),
        wall_loops=str(settings.get("walls", walls)),
        sparse_infill_density=f"{settings.get('infill', infill)}%",
        enable_support="1" if enable else "0",
        support_type=settings.get("support_type", "tree") + "(auto)",
        support_threshold_angle=str(round(90 - printer.max_overhang_deg)),
        brim_type=brim_type,
        brim_width="6" if brim_type == "outer_only" else "5",
    )

    finish = settings.get("finish", "standard")
    ironing = settings.get("ironing", "auto")
    if finish != "standard":
        # Keep roughly the standard 0.6 mm floor even with finer layers.
        result.update(
            outer_wall_speed="60" if finish == "smooth" else "40",
            seam_position="back",
            bottom_shell_layers=str(max(3, math.ceil(0.6 / layer - 1e-6))),
            resolution="0.008" if finish == "smooth" else "0.005",
        )
        if ironing == "auto":
            ironing = "on" if flat_top and printer.material == "PLA" and purpose != "fit" else "off"
    if ironing != "auto":
        result["ironing_type"] = "topmost" if ironing == "on" else "no ironing"
    return result


def orientation(part, mesh, settings, name):
    """Score bed faces in mesh space, then rotate the actual CAD solid once."""
    import numpy as np
    import build123d as bd
    from . import printer

    down = settings.get("down", "auto")
    if isinstance(down, dict):
        down = down.get(name, "auto")
    if down == "keep":
        down = "bottom"
    load = settings.get("load_axis")
    # Axis and sign of the model vector pointing UP, then a CAD transform.
    faces = {
        "bottom": (2, 1, bd.Axis.X, 0),
        "top": (2, -1, bd.Axis.X, 180),
        "left": (0, 1, bd.Axis.Y, -90),
        "right": (0, -1, bd.Axis.Y, 90),
        "front": (1, 1, bd.Axis.X, 90),
        "back": (1, -1, bd.Axis.X, -90),
    }
    sizes = np.ptp(mesh.verts, axis=0)
    normals, areas, centers = mesh.face_normals, mesh.areas, mesh.centroids
    limit = -math.sin(math.radians(printer.max_overhang_deg))
    bx, by, bz = printer.build_volume
    bx -= 2 * printer.margin
    by -= 2 * printer.margin
    candidates = []
    for face, (axis, sign, rotation, angle) in faces.items():
        if down != "auto" and down != face:
            continue
        if load == "xyz"[axis]:
            if down == "auto":
                continue
            raise ValueError(
                "Selected face would put the load across layers. Recheck the intended orientation."
            )
        z = sign * mesh.verts[:, axis]
        nz = sign * normals[:, axis]
        plate = (sign * centers[:, axis] - z.min()) < 0.05
        flat = plate & (nz < -0.999)
        contact = float(areas[flat].sum())
        over = float(areas[(nz < limit - 1e-6) & ~plate].sum())
        horizontal = [k for k in range(3) if k != axis]
        w, d = sizes[horizontal]
        h = float(sizes[axis])
        base_span = 0.0
        if flat.any():
            points = mesh.verts[mesh.tris[flat].ravel()][:, horizontal]
            base_span = float(np.ptp(points, axis=0).min())
        # Prefer broad, stable contact and few unsupported faces. Preserve intentional
        # CAD orientation when the improvement would be small.
        slender = h / max(base_span, 0.1)
        fragile = contact < max(15, 0.04 * w * d) or slender > 3
        fits = (w <= bx and d <= by) or (w <= by and d <= bx)
        yaw = 0
        if not fits and down == "auto":
            for deg in (45, -45, 30, -30, 60, -60):
                # Use actual rotated coordinates for the diagonal fit.
                rot = part.rotate(rotation, angle) if angle else part
                bb = rot.rotate(bd.Axis.Z, deg).bounding_box().size
                if bb.X <= bx and bb.Y <= by:
                    fits = True
                    yaw = deg
                    break
        score = (
            int(not fits or h > bz),
            int(contact < 0.5),
            over
            + max(0, slender - 2) * 25
            + (40 if fragile else 0)
            + 0.15 * h
            - 6 * math.log1p(contact)
            + (0 if face == "bottom" else 12),
        )
        info = dict(down=face, yaw=yaw, contact_mm2=round(contact, 1), brim=bool(fragile))
        candidates.append((score, info, rotation, angle))
    _, info, axis, angle = min(candidates, key=lambda item: item[0])
    if angle:
        part = part.rotate(axis, angle)
    if info["yaw"]:
        part = part.rotate(bd.Axis.Z, info["yaw"])
    return part, info


def supported(result, sliced):
    """Only resolve overhangs when supports are present on the matching plate."""
    from . import printer

    if (
        printer.engine == "orca"
        or result.warnings
        or sliced.warnings
        or result.process.get("enable_support") != "1"
    ):
        return False
    files = [p.name for p in result.files if p.suffix == ".stl"]
    if len(files) != len(result.parts):
        return False
    for filename, part in zip(files, result.parts.values()):
        if not part.warnings:
            continue
        if not part.overhang_warning or part.warnings != [part.overhang_warning]:
            return False
        matches = [p for p in sliced.details if filename in p["pieces"]]
        if len(matches) != 1 or not matches[0]["supports"]:
            return False
        # A plate-wide flag cannot prove support for multiple pieces.
        if len(matches[0]["pieces"]) != 1:
            return False
    return True
