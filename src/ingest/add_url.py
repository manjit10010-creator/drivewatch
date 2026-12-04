"""Add one zip to data/manifest.json by its URL, for files the data page does not link.

Run:  python -m src.ingest.add_url <url>
It only asks the server for the headers; downloader.py does the download.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlparse

import requests

from src.ingest.scraper import FILE_RE, MANIFEST_PATH, USER_AGENT


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    args = ap.parse_args()

    name = Path(urlparse(args.url).path).name
    match = FILE_RE.search(name)
    if not match:
        raise SystemExit(f"Not a Drive Stats zip name: {name}")

    entries = json.loads(args.manifest.read_text())
    if any(e["url"] == args.url for e in entries):
        print(f"{name} is already in the manifest")
        return

    r = requests.head(args.url, headers={"User-Agent": USER_AGENT}, allow_redirects=True, timeout=30)
    r.raise_for_status()
    size = r.headers.get("Content-Length")

    quarter, year = match.group(1), int(match.group(2))
    entries.append({
        "file_name": name,
        "url": args.url,
        "year": year,
        "quarter": int(quarter) if quarter else None,
        "size_bytes": int(size) if size else None,
        "status": "pending",
        "sha256": None,
    })
    entries.sort(key=lambda e: (e["year"], e["quarter"] or 0))
    args.manifest.write_text(json.dumps(entries, indent=2))
    print(f"Added {name} ({size} bytes). The manifest now has {len(entries)} entries")


if __name__ == "__main__":
    main()
