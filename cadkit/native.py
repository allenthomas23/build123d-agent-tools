"""Native VTK viewer. Prepares the current design in a separate CLI process."""

import base64
import hashlib
import subprocess
import json
import sys
import time
from pathlib import Path

import numpy as np
import vtk

from .mesh import Mesh
from . import printer
from .render import Item, _frame, _grid_actor, _part_actor, _text


def read_scene(path, metadata=False):
    # Use the same embedded binary triangles as the portable viewer. No HTML
    # execution, network service or imports from the user's design.
    page = path.read_text(encoding="utf8")
    model = json.JSONDecoder().raw_decode(page.split("const data=", 1)[1])[0]

    def decode(items, faces, features):
        result = []
        for index, (encoded, color) in enumerate(items):
            pts = np.frombuffer(base64.b64decode(encoded), dtype="<f4").reshape(-1, 3).astype(float)
            if not len(pts) or not np.isfinite(pts).all():
                raise ValueError("Empty geometry")
            mesh = Mesh(
                pts,
                np.arange(len(pts)).reshape(-1, 3),
                np.frombuffer(base64.b64decode(faces[index]), dtype="<i4") if faces else np.empty(0),
            )
            mesh.features = features[index] if features else {}
            result.append(Item(mesh, tuple(color)))
        return result

    scene = (
        decode(model["layout"], model.get("faces"), model.get("features")),
        decode(model["assembled"], model.get("assembly_faces"), model.get("assembly_features")),
        model["sizes"],
    )
    if metadata:
        return (*scene, model.get("names", []), model.get("assembly_names", []))
    return scene


def print_command(folder, stamp):
    """Replay only known build options, never printer commands from a design."""
    from .planning import KEYS

    source = folder / (folder.name + ".py")
    files = folder / "files"
    report = json.loads((files / "report.json").read_text(encoding="utf8"))
    replay = report.get("preview")
    if (
        not replay
        or replay["stamp"] != stamp
        or (files / "preview.html").stat().st_mtime_ns != stamp
        or hashlib.sha256(source.read_bytes()).hexdigest() != replay["source"]
    ):
        raise ValueError("Rebuild this design first.")
    cmd = [
        sys.executable,
        "-m",
        "cadkit.cli",
        "print",
        str(source),
        "--printer=" + report["printer"],
        "--material=" + report["material"],
    ]
    for key, value in replay["overrides"].items():
        cmd.append(f"--set={key}={value}")
    for key in KEYS:
        value = replay["settings"].get(key)
        # Per-piece orientations are read from the unchanged source.
        if key != "material" and value is not None and not isinstance(value, dict):
            cmd.append(f"--{key.replace('_', '-')}={value}")
    return cmd


class Viewer:
    def __init__(self, folder, offscreen=False):
        from .graphics import needs_software

        if needs_software():
            raise RuntimeError("The native preview needs desktop graphics access.")
        self.folder = Path(folder)
        self.preview = self.folder / "files" / "preview.html"
        self.status = self.folder / ".status"
        self.window = vtk.vtkRenderWindow()
        self.window.SetWindowName(self.folder.name.replace("_", " ").title() + "  ·  CAD preview")
        self.window.SetSize(1024, 720)
        self.window.SetMultiSamples(4)
        self.window.SetOffScreenRendering(offscreen)
        self.renderer = vtk.vtkRenderer()
        self.renderer.SetBackground(0.95, 0.96, 0.98)
        self.window.AddRenderer(self.renderer)
        self.lights = vtk.vtkLightKit()
        self.lights.AddLightsToRenderer(self.renderer)
        self.camera = self.renderer.GetActiveCamera()
        self.interactor = vtk.vtkRenderWindowInteractor()
        self.interactor.SetRenderWindow(self.window)
        self.interactor.SetInteractorStyle(vtk.vtkInteractorStyleTrackballCamera())
        self.interactor.AddObserver("KeyPressEvent", self.key)
        self.interactor.AddObserver("TimerEvent", self.tick)
        self.title = _text("", 0.035, 0.916, 21, True)
        self.dimensions = _text("", 0.035, 0.87, 15)
        self.dimensions.GetTextProperty().SetVerticalJustificationToTop()
        self.message = _text("", 0.035, 0.088, 17, True)
        self.hint = _text("", 0.035, 0.039, 14)
        for actor in (self.title, self.dimensions, self.message, self.hint):
            self.renderer.AddViewProp(actor)
        self.progress = _text("", 0.5, 0.95, 22, True)
        style = self.progress.GetTextProperty()
        style.SetJustificationToCentered()
        style.SetVerticalJustificationToCentered()
        style.SetBackgroundColor(1, 0.96, 0.96)
        style.SetBackgroundOpacity(1)
        style.SetFrameColor(1, 0.96, 0.96)
        style.FrameOn()
        style.SetFrameWidth(7)
        self.progress.VisibilityOff()
        self.progress.PickableOff()
        self.renderer.AddViewProp(self.progress)
        self.actors = []
        self.assembled = None
        self.stamp = None
        self.last_message = None
        from .inspect_view import Inspector

        self.inspector = Inspector(self)
        self.revision = None
        self.shortcuts = _text(
            "Click a face to select    D dimensions    M measure    [  ] revisions    L latest    P sliced preview",
            0.035,
            0.012,
            13,
        )
        self.renderer.AddViewProp(self.shortcuts)
        self.worker = None
        self.notice = None
        self.button = self.add_button("  Prepare to Print  ", 0.935)
        self.reset_button = self.add_button("  Reset View  ", 0.86)
        self.reload()

    def add_button(self, label, y):
        button = _text(label, 0.965, y, 16, True)
        style = button.GetTextProperty()
        style.SetFrameColor(0.20, 0.27, 0.36)
        style.SetBackgroundColor(0.20, 0.27, 0.36)
        style.SetJustificationToRight()
        style.SetVerticalJustificationToCentered()
        style.SetColor(1, 1, 1)
        style.SetBackgroundOpacity(1)
        style.FrameOn()
        style.SetFrameWidth(8)
        button.PickableOff()
        self.renderer.AddViewProp(button)
        return button

    def update_button(self, busy):
        disabled = busy or self.revision is not None
        color = (0.39, 0.45, 0.52) if disabled else (0.02, 0.36, 0.61)
        style = self.button.GetTextProperty()
        style.SetFrameColor(*color)
        style.SetBackgroundColor(*color)
        self.button.SetInput("  Preparing…  " if self.worker else "  Prepare to Print  ")

    def button_hit(self, button, x, y):
        bounds = [0.0] * 4
        button.GetBoundingBox(self.renderer, bounds)
        origin_x, origin_y = button.GetPositionCoordinate().GetComputedDisplayValue(self.renderer)
        return bounds[0] <= x - origin_x <= bounds[1] and bounds[2] <= y - origin_y <= bounds[3]

    def prepare(self):
        if self.worker is not None:
            return
        if self.revision is not None:
            self.inspector.info.SetInput("Press L for the latest design before printing.")
            self.window.Render()
            return
        try:
            if self.current_status().endswith("…"):
                return
            cmd = print_command(self.folder, self.stamp)
            with (self.folder / "files" / "prepare.log").open("w") as log:
                self.worker = subprocess.Popen(cmd, cwd=printer.ROOT, stdout=log, stderr=subprocess.STDOUT)
            self.inspector.info.SetInput("")
            self.notice = None
        except (OSError, ValueError, KeyError, TypeError):
            self.inspector.info.SetInput("Could not prepare. Ask the agent to rebuild this design.")
        self.tick()
        self.window.Render()

    def reload(self, revision=None):
        stamp = self.preview.stat().st_mtime_ns
        path = revision if revision else self.preview
        layout, assembly, sizes, self.part_names, self.assembly_names = read_scene(path, True)
        self.revision = int(revision.stem) if revision else None
        (self.folder / "selection.json").unlink(missing_ok=True)
        assembled = bool(assembly) and self.assembled is not False
        self.show(assembly if assembled else layout, assembled, bool(assembly), sizes)
        self.layout, self.assembly, self.sizes = layout, assembly, sizes
        self.stamp = stamp
        self.notice = None
        self.update_button(False)

    def show(self, items, assembled, can_toggle, sizes):
        verts = np.vstack([i.mesh.verts for i in items])
        lo, hi = verts.min(axis=0), verts.max(axis=0)
        center = (lo + hi) / 2
        actors = [_part_actor(i) for i in items]
        extent = np.maximum((hi - lo)[:2], np.array(printer.build_volume[:2])) / 2
        grid = _grid_actor(np.r_[center[:2] - extent + 5, lo[2]], np.r_[center[:2] + extent - 5, hi[2]])
        actors.append(grid)
        for a in actors:
            a.SetPosition(*(-center))
        for a in self.actors:
            self.renderer.RemoveActor(a)
        for a in actors:
            self.renderer.AddActor(a)
        self.actors = actors
        self.assembled = assembled
        old_span = np.linalg.norm(np.ptp(self.verts, axis=0)) if self.stamp else None
        self.verts = verts - center
        self.names = self.assembly_names if assembled else self.part_names
        self.inspector.refresh(lo, hi, center, items)
        self.view_name = "Assembled" if assembled else "Print layout"
        if self.revision is not None:
            self.view_name += f"   /   Revision {self.revision}"
        self.update_title(self.progress.GetVisibility())
        self.dimensions.SetInput("\n".join(sizes))
        self.hint.SetInput(
            "Drag to rotate    Shift-drag to pan    Scroll to zoom    0 reset view    10 mm grid"
            + ("    Space switches views" if can_toggle else "")
        )
        if self.stamp is None:
            self.reset()
        elif not 0.72 < np.linalg.norm(hi - lo) / old_span < 1.25:
            self.reset_scale()
        else:
            self.renderer.ResetCameraClippingRange()

    def update_title(self, busy):
        # The window already shows the part name. Leave room for progress on narrow screens.
        prefix = "" if busy else self.folder.name.replace("_", " ").title() + "   /   "
        self.title.SetInput(prefix + self.view_name)

    def reset(self):
        w, h = self.window.GetSize()
        _frame(self.camera, self.verts, (1, -1, 0.77), (0, 0, 1), w / max(1, h), fill=0.66)
        self.renderer.ResetCameraClippingRange()

    def key(self, caller, event):
        key = caller.GetKeySym()
        if key == "space" and self.assembly:
            self.show(self.layout if self.assembled else self.assembly, not self.assembled, True, self.sizes)
            self.reset_scale()
        elif key == "d":
            self.inspector.toggle()
        elif key in ("bracketleft", "bracketright", "l"):
            versions = sorted((self.folder / "revisions").glob("[0-9]*.html"))
            index = next(
                (i for i, path in enumerate(versions) if int(path.stem) == self.revision), len(versions)
            )
            if key == "bracketleft":
                if (
                    self.revision is None
                    and versions
                    and versions[-1].with_suffix(".py").is_file()
                    and versions[-1].with_suffix(".py").read_bytes()
                    == (self.folder / (self.folder.name + ".py")).read_bytes()
                ):
                    index -= 1
                index = max(0, index - 1)
            else:
                index = len(versions) if key == "l" else index + 1
            self.reload(versions[index] if index < len(versions) else None)
            self.reset_scale()
        elif key == "p":
            from .extras import open_slice

            try:
                if self.revision is not None:
                    raise ValueError("Press L for the current version first.")
                open_slice(self.folder)
            except (OSError, ValueError, RuntimeError) as exc:
                self.inspector.info.SetInput(str(exc)[:100])
        elif key in ("m", "M"):
            self.inspector.toggle_measure()
        elif key in ("Home", "0", "KP_0"):
            self.reset()
        else:
            return
        self.window.Render()

    def reset_scale(self):
        # Fit the other arrangement without losing the chosen viewing direction.
        cam = self.camera
        w, h = self.window.GetSize()
        _frame(
            cam,
            self.verts,
            -np.array(cam.GetDirectionOfProjection()),
            cam.GetViewUp(),
            w / max(1, h),
            fill=0.66,
        )
        self.renderer.ResetCameraClippingRange()

    def current_status(self):
        state = self.status.read_text(encoding="utf8").strip() if self.status.exists() else "Ready"
        if state.endswith("…") and time.time() - self.status.stat().st_mtime > 1200:
            return "Update interrupted. Showing the last good model."
        return state

    def tick(self, *args):
        changed = False
        try:
            if self.preview.stat().st_mtime_ns != self.stamp:
                self.reload()
                changed = True
            state = self.current_status()
        except (OSError, ValueError, KeyError, IndexError):
            state = "Waiting for a complete update. Showing the last good model."
        if self.worker is not None:
            code = self.worker.poll()
            if code is None:
                if not state.endswith("…"):
                    state = "Preparing print…"
            else:
                self.worker = None
                self.notice = (
                    "Review and confirm in your slicer. Nothing sent."
                    if code == 0
                    else "Preparation failed. Ask the agent to check files/prepare.log."
                )
                changed = True
        elif self.notice and state.endswith("…"):
            self.notice = None
        state = self.notice or state
        busy = state.endswith("…")
        self.update_button(busy)
        self.update_title(busy)
        self.progress.SetVisibility(busy)
        self.message.SetVisibility(not busy)
        if busy:
            self.progress.SetInput(f"  {state}  ")
            red = 0.78 + 0.12 * np.sin(time.monotonic() * 4)
            self.progress.GetTextProperty().SetColor(red, 0.035, 0.06)
            changed = True
        if state != self.last_message:
            self.message.SetInput(state)
            warn = any(word in state.lower() for word in ("warning", "failed", "interrupted"))
            self.message.GetTextProperty().SetColor(*((0.72, 0.26, 0.08) if warn else (0.07, 0.35, 0.61)))
            self.last_message = state
            changed = True
        if changed:
            self.window.Render()

    def run(self):
        self.interactor.Initialize()
        self.window.SetWindowName(self.folder.name.replace("_", " ").title() + "  ·  CAD preview")
        self.tick()
        self.interactor.CreateRepeatingTimer(160)
        self.interactor.Start()


if __name__ == "__main__":
    Viewer(sys.argv[1]).run()
