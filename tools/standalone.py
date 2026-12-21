"""Bundle the lab and LiteSVM replay into one offline HTML file."""

import argparse
import hashlib
from base64 import b64encode
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def bundle():
    page = (ROOT / "index.html").read_text(encoding="utf8")
    for tag, files in (
        ("style", ["style.css"]),
        ("script", ["float.js", "trace.js", "orbit.js", "lab.js"]),
    ):
        hashes = []
        for name in files:
            data = (ROOT / name).read_text(encoding="utf8")
            ref = (
                f'<script src="{name}"></script>'
                if tag == "script"
                else f'<link rel="stylesheet" href="{name}">'
            )
            if page.count(ref) != 1 or f"</{tag}" in data.lower():
                raise ValueError(f"Cannot embed {name}")
            digest = b64encode(hashlib.sha256(data.encode()).digest()).decode()
            hashes.append(f"'sha256-{digest}'")
            page = page.replace(ref, f"<{tag}>{data}</{tag}>")
        page = page.replace(f"{tag}-src 'self'", f"{tag}-src " + " ".join(hashes))
    if "<script src=" in page or "<link rel=" in page or "'self'" in page:
        raise ValueError("External resource remains")
    return page


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("Rattle-Float.html"))
    args = parser.parse_args()
    args.output.write_text(bundle(), encoding="utf8")
