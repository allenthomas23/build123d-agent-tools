"""Generate a searchable offline index of private designs."""

import json
import webbrowser
from html import escape
from . import printer


def gallery(no_open=False):
    root = printer.ROOT / "designs"
    root.mkdir(exist_ok=True)
    cards = []
    for report in sorted(root.glob("*/files/report.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        folder = report.parent.parent
        data = json.loads(report.read_text())
        log = folder / "history.jsonl"
        events = (
            [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
            if log.exists()
            else []
        )
        jobs = [
            e
            for e in events
            if e["event"] in {"started", "finished", "alert", "reported problem", "fit result"}
        ]
        history = "".join(
            "<li>"
            + escape(e["time"][:10] + " · " + e["event"] + " " + e.get("symptom", e.get("fit", "")))
            + "</li>"
            for e in reversed(jobs)
        )
        sizes = "<br>".join(
            escape(
                (n.capitalize() + "  " if len(data["parts"]) > 1 else "")
                + " × ".join(f"{x:g}" for x in p["size_mm"])
                + " mm"
            )
            for n, p in data["parts"].items()
        )
        title = escape(folder.name.replace("_", " ").capitalize())
        files = report.parent
        image = escape((files / "views.png").as_uri())
        preview = (
            escape((files / "preview.html").as_uri())
            if (files / "preview.html").exists()
            else escape(files.as_uri())
        )
        versions = len(list((folder / "revisions").glob("*.py")))
        cards.append(f"""<article><a href="{preview}"><div class=thumb><img loading=lazy alt="{title}" src="{image}"></div>
        <h2>{title}</h2></a><div>{sizes}</div><p>{escape(data["material"])} · {versions} revision{"s" if versions != 1 else ""}</p>
        <a href="{escape(files.as_uri())}">Files</a><details><summary>Print history</summary><ul>{history or "No prints recorded"}</ul></details></article>""")
    index = root / "index.html"
    index.write_text(
        """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
    <title>My designs</title><style>body{background:#f5f6f8;color:#182c3a;font:15px system-ui;margin:5% auto;width:90%;max-width:1150px}
    main{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(285px,100%),1fr));gap:24px}
    article{padding:18px;background:white;border-radius:16px;box-shadow:0 4px 18px #182c3a0d}a{color:#156286}
    a:has(h2){text-decoration:none}h2{font-size:20px}input{border:1px solid #ccd5df;padding:12px;border-radius:8px;margin-bottom:24px;width:min(90%,340px);font:inherit}
    .thumb{aspect-ratio:1.1;overflow:hidden;border-radius:10px}.thumb img{width:300%;margin-top:-15%}
    details{margin-top:12px}summary{cursor:pointer}p{color:#567}</style>
    <h1>My designs</h1><input type=search placeholder="Search designs" aria-label="Search designs"><main>"""
        + ("".join(cards) or "Your first built design will appear here.")
        + """</main><script>document.querySelector('input').oninput=e=>document.querySelectorAll('article').forEach(a=>a.hidden=!a.textContent.toLowerCase().includes(e.target.value.toLowerCase()))</script>""",
        encoding="utf8",
    )
    print(index)
    if not no_open:
        webbrowser.open(index.as_uri())
    return 0
