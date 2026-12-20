"""Render the same six views on the CPU without initializing a window."""

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _raster(pixels, depth, triangle, color):
    # Rasterize the clipped bounding box with barycentric depth interpolation.
    a, b, c = triangle
    u, v = b - a, c - a
    det = u[0] * v[1] - v[0] * u[1]
    if det < 1e-8:  # back face or edge-on
        return
    x0, y0 = np.maximum(np.ceil(triangle[:, :2].min(axis=0)).astype(int), 0)
    x1, y1 = np.minimum(np.floor(triangle[:, :2].max(axis=0)).astype(int) + 1, depth.shape[::-1])
    if x0 >= x1 or y0 >= y1:
        return
    x = np.arange(x0, x1) - a[0]
    y = np.arange(y0, y1)[:, None] - a[1]
    s = (x * v[1] - y * v[0]) / det
    t = (y * u[0] - x * u[1]) / det
    z = a[2] + s * u[2] + t * v[2]
    previous = depth[y0:y1, x0:x1]
    keep = (s >= -1e-8) & (t >= -1e-8) & (s + t <= 1.00000001) & (z > previous)
    previous[keep] = z[keep]
    pixels[y0:y1, x0:x1][keep] = color


def _view(items, verts, direction, up, width, grid):
    eye = np.array(direction, dtype=float)
    eye /= np.linalg.norm(eye)
    right = np.cross(up, eye)
    right /= np.linalg.norm(right)
    axes = np.column_stack((right, np.cross(eye, right), eye))
    projected = verts @ axes
    scale = width * 0.86 / max(np.ptp(projected[:, :2], axis=0).max(), 1e-6)
    shift = width / 2 - (projected.min(axis=0) + projected.max(axis=0)) * scale / 2
    image = Image.new("RGB", (width, width), "white")
    if grid and eye[2] > 0:
        draw = ImageDraw.Draw(image)
        lo = np.floor(verts.min(axis=0) / 10) * 10 - 10
        hi = np.ceil(verts.max(axis=0) / 10) * 10 + 10
        lo[2] = hi[2] = verts[:, 2].min()
        for axis in (0, 1):
            for pos in np.arange(lo[axis], hi[axis] + 1, 10):
                line = np.array([lo, hi])
                line[:, axis] = pos
                xy = (line @ axes * scale + shift)[:, :2]
                draw.line(list(xy.ravel()), fill=(215, 220, 230), width=2)
    pixels = np.array(image)
    depth = np.full((width, width), -np.inf)
    for item in items:
        mesh = item.mesh
        points = mesh.verts @ axes * scale + shift
        colors = np.tile(np.asarray(item.color), (len(mesh.tris), 1))
        for highlight, mask in (item.highlight or {}).items():
            colors[mask] = highlight
        light = np.clip(mesh.face_normals @ axes @ [-0.35, 0.45, 0.8], 0, 1)
        colors = (colors * (135 + 120 * light[:, None])).astype(np.uint8)
        for tri, color in zip(points[mesh.tris], colors):
            _raster(pixels, depth, tri, color)
    return Image.fromarray(pixels[::-1].copy())


def render(items, path, title, legend, size, grid):
    from .render import VIEWS

    cell = size // 3
    image = Image.new("RGB", (size, cell * 2 + 64), (237, 237, 243))
    draw = ImageDraw.Draw(image)
    draw.text((14, 8), title, fill="#242634", font=ImageFont.load_default(size=19))
    draw.text((14, 36), legend, fill="#35394b", font=ImageFont.load_default(size=15))
    verts = np.vstack([item.mesh.verts for item in items])
    for index, (name, direction, up) in enumerate(VIEWS):
        x, y = index % 3 * cell, index // 3 * cell + 64
        tile = _view(items, verts, direction, up, cell * 2, grid)
        image.paste(tile.resize((cell, cell), Image.Resampling.LANCZOS), (x, y))
        draw.text((x + 12, y + 8), name, fill="#242634", font=ImageFont.load_default(size=15))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path
