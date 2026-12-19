"""Additional design review. Never turns warnings into approval."""

import json


def checklist(data):
    findings = []
    for name, part in data["parts"].items():
        w, d, h = part["size_mm"]
        contact = data.get("orientations", {}).get(name, {}).get("contact_mm2", 0)
        if contact and contact < 0.1 * w * d or h > 3 * min(w, d):
            findings.append(f"{name}: check stability and first-layer contact.")
        if part["overhang_mm2"] > 1:
            findings.append(f"{name}: verify support removal and inspect the first unsupported layers.")
        if max(w, d, h) > 100:
            findings.append(f"{name}: check a small fit sample before committing to the full size.")
        if part.get("thin_wall_mm2"):
            findings.append(f"{name}: reinforce the highlighted wall before slicing.")
    if len(data["parts"]) > 1:
        findings.append("Check insertion order, fit clearance and tool access for mating pieces.")
    if int(data.get("process", {}).get("wall_loops", 0)) >= 4:
        findings.append("Check the load direction and stress at bends against layer orientation.")
    return findings


def removal(parts, moving, axis):
    import build123d as bd

    if moving not in parts or len(parts) < 2:
        raise ValueError(f"Choose a moving piece in an assembly from {list(parts)}.")
    i = "xyz".index(axis[-1])
    sign = -1 if axis.startswith("-") else 1
    body = parts[moving]
    others = {n: p for n, p in parts.items() if n != moving}
    edge = lambda p: max(sign * tuple(pt)[i] for pt in (p.bounding_box().min, p.bounding_box().max))
    start = min(sign * tuple(pt)[i] for pt in (body.bounding_box().min, body.bounding_box().max))
    distance = max(0, max(map(edge, others.values())) - start) + 0.1
    for step in range(33):
        delta = [0.0, 0.0, 0.0]
        delta[i] = sign * distance * step / 32
        test = body.moved(bd.Location(tuple(delta)))
        for name, solid in others.items():
            try:
                overlap = test & solid
                if overlap is not None and overlap.volume > 1e-3:
                    return f"{moving} hits {name} after {abs(delta[i]):.2f} mm along {axis}."
            except Exception as exc:
                raise ValueError("Could not verify the assembly path.") from exc
    return None


def review(folder, moving=None, axis="z"):
    report = folder / "files/report.json"
    source = folder / (folder.name + ".py")
    if source.stat().st_mtime_ns > report.stat().st_mtime_ns:
        raise ValueError("Build the latest design before reviewing.")
    data = json.loads(report.read_text())
    issues = list(data["warnings"]) + [w for part in data["parts"].values() for w in part["warnings"]]
    for line in issues + checklist(data):
        print("-", line)
    if moving:
        from .build import as_parts, load_module, params_of
        from . import printer

        printer.select_material(data["material"])
        printer.layer_height = float(data["process"]["layer_height"])
        module = load_module(source, {})
        if (
            not hasattr(module, "assemble")
            or json.loads(json.dumps(params_of(module), default=str)) != data["params"]
        ):
            raise ValueError("Rebuild without temporary overrides and supply assemble(parts).")
        pieces = module.assemble(as_parts(module.make(), folder.name))
        result = removal(pieces, moving, axis)
        if result:
            print(result)
            return 3
        print("No collision at 33 sampled positions. Check between samples and verify physical clearance.")
    print("Inspect the design against its intended use. This does not certify strength or fit.")
    return 3 if issues else 0
