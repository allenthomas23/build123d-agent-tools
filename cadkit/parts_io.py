"""Local, editable reference models and small fit samples."""

from pathlib import Path
import shutil

from .library import directory, record


def read_solid(path):
    import build123d as bd

    path = Path(path)
    if path.suffix.lower() in {".step", ".stp"}:
        return bd.import_step(str(path))
    import vtk

    reader = vtk.vtkSTLReader()
    reader.SetFileName(str(path))
    reader.MergingOn()
    reader.Update()
    data = reader.GetOutput()
    if not 1 <= data.GetNumberOfCells() <= 20000:
        raise ValueError("Use a closed STL with up to 20,000 triangles, or a STEP file.")
    edges = vtk.vtkFeatureEdges()
    edges.SetInputData(data)
    edges.FeatureEdgesOff()
    edges.ManifoldEdgesOff()
    edges.BoundaryEdgesOn()
    edges.NonManifoldEdgesOn()
    edges.Update()
    if edges.GetOutput().GetNumberOfCells():
        raise ValueError("Open or non-manifold STL. Repair it or supply STEP.")
    faces = []
    for i in range(data.GetNumberOfCells()):
        c = data.GetCell(i)
        points = [data.GetPoint(c.GetPointId(k)) for k in range(3)]
        faces.append(bd.Face(bd.Wire.make_polygon(points, close=True)))
    solid = bd.Solid(bd.Shell(faces)).clean()
    if not solid.is_valid or solid.volume <= 0:
        raise ValueError("STL conversion failed. Use a single closed solid or STEP.")
    return solid


def new_folder(name):
    folder = directory(name)
    if folder.exists():
        raise ValueError("That design already exists. Choose another name.")
    folder.mkdir(parents=True)
    return folder


def import_part(args):
    ext = args.file.suffix.lower()
    if ext not in {".step", ".stp", ".stl"} or not args.file.is_file():
        raise ValueError("Choose a STEP or STL file.")
    folder = new_folder(args.name)
    asset = folder / ("original" + ext)
    shutil.copyfile(args.file, asset)
    source = folder / (args.name + ".py")
    source.write_text(f'''"""Imported reference in millimeters. Edit make() to add or cut features."""
from pathlib import Path
from build123d import *
from cadkit.parts_io import read_solid

SCALE = 1.0

def make():
    body=read_solid(Path(__file__).with_name("{asset.name}"))
    return body.scale(SCALE) if SCALE!=1 else body
''')
    return source


def coupon(diameter, flat=None, slot=False):
    import build123d as bd
    from . import fit

    if not 1 <= diameter <= 40 or (flat is not None and not 0 < flat < diameter):
        raise ValueError("Check diameter (1–40 mm) and flat-to-edge measurement.")
    pitch = diameter + 9
    body = bd.Box(3 * pitch, diameter + 14, 4)
    for i, kind in enumerate(("snug", "sliding", "loose")):
        x = (i - 1) * pitch
        width = fit.slot(diameter, kind)
        if slot:
            tool = bd.Box(width, diameter + 1, 6)
        else:
            r = fit.hole(diameter, kind) / 2
            tool = bd.Cylinder(r, 6)
            if flat is not None:
                edge = flat - diameter / 2 + fit.gap(kind)
                tool &= bd.Pos(edge - r, 0) * bd.Box(2 * r, 2 * r + 1, 7)
        body -= bd.Pos(x, 2) * tool
        # One, two or three tactile notches identify the trial.
        for n in range(i + 1):
            body -= bd.Pos(x + 3.1 * (n - i / 2), -diameter / 2 - 7) * bd.Box(1.5, 3, 6)
    return body


def fit_test(args):
    parent = directory(args.name)
    if not (parent / (args.name + ".py")).is_file():
        raise ValueError("Choose a saved design.")
    if args.winner:
        record(args.name, "fit result", fit=args.winner)
        print("Saved", args.winner, "for this design. Apply the result to its fit helper.")
        return
    if args.size is None or not 1 <= args.size <= 40:
        raise ValueError("Give a measured --size in mm.")
    if args.flat is not None and (args.slot or not 0 < args.flat < args.size):
        raise ValueError("Use a flat-to-edge distance smaller than the round shaft diameter.")
    name = args.name + "_fit"
    count = 1
    while directory(name).exists():
        count += 1
        name = f"{args.name}_fit_{count}"
    folder = new_folder(name)
    path = folder / (name + ".py")
    path.write_text(f'''"""Trial for {args.name}. Notches 1 snug, 2 sliding, 3 loose."""
from cadkit.parts_io import coupon

PRINT = {{"use":"fit","down":"keep"}}
SIZE={args.size!r}
FLAT={args.flat!r}
SLOT={args.slot!r}

def make():
    return coupon(SIZE,FLAT,SLOT)
''')
    record(args.name, "fit test", sample=name, size=args.size, flat=args.flat, slot=args.slot)
    print("Try the opening with one, two or three notches. 1 snug, 2 sliding, 3 loose.")
    return path


def sample(args):
    """Extract an axis-aligned fit region from a built piece in print coordinates."""
    import json, math

    folder = directory(args.name)
    report = folder / "files/report.json"
    data = json.loads(report.read_text())
    if (folder / (args.name + ".py")).stat().st_mtime_ns > report.stat().st_mtime_ns:
        raise ValueError("Rebuild the design before extracting a sample.")
    pieces = list(data["parts"])
    if args.piece not in pieces and (args.piece or len(pieces) != 1):
        raise ValueError(f"Choose --piece from {pieces}")
    suffix = "-" + args.piece if len(pieces) > 1 else ""
    original = folder / "files" / (args.name + suffix + ".step")
    if not all(math.isfinite(v) for v in args.bounds) or min(args.bounds[3:]) <= 0:
        raise ValueError("Give an origin and three positive lengths in mm.")
    name = args.name + "_sample"
    n = 1
    while directory(name).exists():
        n += 1
        name = f"{args.name}_sample_{n}"
    dst = new_folder(name)
    shutil.copyfile(original, dst / "original.step")
    source = dst / (name + ".py")
    source.write_text(f'''"""Fit section of {args.name} in the original print orientation."""
from pathlib import Path
from build123d import *
PRINT={{"down":"keep","material":{data["material"]!r},"layer":{float(data["process"]["layer_height"])!r}}}
BOUNDS={args.bounds!r}

def make():
    source=import_step(str(Path(__file__).with_name("original.step")))
    x,y,z,w,d,h=BOUNDS
    return source & (Pos(x,y,z)*Box(w,d,h,align=(Align.MIN,)*3))
''')
    record(args.name, "sample", sample=name, bounds=args.bounds, piece=args.piece)
    return source
