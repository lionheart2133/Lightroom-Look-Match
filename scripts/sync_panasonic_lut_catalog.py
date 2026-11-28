#!/usr/bin/env python3
"""Synchronize Panasonic LUMIX LUT metadata and official display samples locally.

The primary source is Panasonic's public LUMIX Color Lab page. The optional
Australia entries are metadata-only unless their nine display images are placed
in ``--au-assets-dir``; Akamai may reject non-browser downloads for those files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]
COLOR_LAB_URL = "https://lumix-base.jpn.panasonic.com/color-lab/"
AU_URL = "https://www.panasonic.com/au/consumer/lumix-cameras-video-cameras/lumix-s-series-full-frame-cameras-learn/article/creator-s-lut.html"
CATALOG = ROOT / "references" / "panasonic-lut" / "catalog-source.json"
SAMPLES = ROOT / "assets" / "panasonic-lut" / "samples"

AU_ENTRIES = [
    ("day-for-night", "DAY FOR NIGHT", "Jon Simo", "1695814869368.jpg", "V-Log", "day-for-night cinematic blue night conversion"),
    ("gritty-cinema", "GRITTY CINEMA", "Jon Simo", "1695814830350.jpg", "V-Log", "gritty high-contrast cinema"),
    ("vintage-vibes", "VINTAGE VIBES", "Jon Simo", "1695814911943.jpg", "V-Log", "warm vintage film nostalgia"),
    ("faded-summer", "FADED SUMMER", "Caleb Hoover", "1695814986689.jpg", "V-Log to Rec.709", "faded warm summer film"),
    ("chasm-lake", "CHASM LAKE", "Devon Williams", "1695815318570.jpg", "V-Log", "cool alpine lake landscape"),
    ("dark-floral", "DARK FLORAL", "Devon Williams", "1695815424331.jpg", "V-Log", "dark moody floral"),
    ("dusty-earth", "DUSTY EARTH", "Devon Williams", "1695815524915.jpg", "V-Log", "muted earthy desert palette"),
    ("leafy-greens", "LEAFY GREENS", "Devon Williams", "1695815654635.jpg", "V-Log", "rich natural green foliage"),
    ("lock-box-forest", "LOCK BOX FOREST", "Devon Williams", "1695815714700.jpg", "V-Log", "deep enclosed forest green"),
]


def fetch(url: str, destination: Path, delay: float = 0.25) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "photo-grade-local-reference/1.0"})
    with urllib.request.urlopen(request, timeout=45) as response:
        destination.write_bytes(response.read())
    time.sleep(delay)


def clean_text(node) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True) if node else "").strip()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def color_lab_entries(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    entries = []
    for number in range(1, 45):
        modal = soup.select_one(f'[data-remodal-id="lut{number}"]')
        if modal is None:
            raise RuntimeError(f"Missing lut{number} on Panasonic Color Lab page")
        title_node = modal.select_one("p.title")
        strong = title_node.select_one("strong") if title_node else None
        if strong:
            strong.extract()
        title = clean_text(title_node)
        creator = clean_text(modal.select_one("p.creator")) or "Panasonic LUMIX Color Lab"
        creator = re.sub(r"^by\s+", "", creator, flags=re.I)
        description = clean_text(modal.select_one("p.text"))
        iframe = modal.select_one("iframe[src*='youtube.com/embed/']")
        after = modal.select_one("img[alt='after']")
        if after:
            sample_url = urljoin(COLOR_LAB_URL, after.get("src"))
            sample_kind = "official_after_image"
        elif iframe:
            video_id = iframe.get("src").split("/embed/", 1)[1].split("?", 1)[0]
            sample_url = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
            sample_kind = "official_example_video_thumbnail"
        else:
            raise RuntimeError(f"No display sample for lut{number}: {title}")
        if number <= 26:
            group, base = "creator-vlog", "V-Log / V-Log L"
        elif number <= 31:
            group, base = "creator-photo-style", "Panasonic Photo Style"
        else:
            group, base = "panasonic-general", "Panasonic Photo Style"
        entries.append({
            "id": f"panasonic-cl-{number:02d}", "name": title, "creator": creator,
            "group": group, "base_profile": base,
            "source_page": f"{COLOR_LAB_URL}#lut{number}",
            "official_description": description,
            "sample": {"url": sample_url, "kind": sample_kind, "local_path": f"../../assets/panasonic-lut/samples/panasonic-cl-{number:02d}.jpg"},
        })
    return entries


def add_au_entries(entries: list[dict], au_assets_dir: Path | None) -> None:
    for slug, name, creator, filename, base, analysis_hint in AU_ENTRIES:
        local_path = f"../../assets/panasonic-lut/samples/panasonic-au-{slug}.jpg"
        entries.append({
            "id": f"panasonic-au-{slug}", "name": name, "creator": creator,
            "group": "creator-vlog", "base_profile": base,
            "source_page": AU_URL,
            "official_description": "To be applied to V-Log to Rec.709 converted LUT." if base == "V-Log to Rec.709" else "To be applied for V-Log.",
            "analysis_hint": analysis_hint,
            "sample": {"url": None, "kind": "official_display_image", "source_filename": filename, "local_path": local_path},
        })
        if au_assets_dir:
            candidates = list(au_assets_dir.rglob(filename))
            if candidates:
                destination = (CATALOG.parent / local_path).resolve()
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(candidates[0], destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, help="Use an already downloaded Color Lab HTML file")
    parser.add_argument("--au-assets-dir", type=Path, help="Directory containing the nine browser-exported AU JPEGs")
    parser.add_argument("--skip-download", action="store_true")
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    args = parser.parse_args()
    if args.html:
        html = args.html.read_text(encoding="utf-8")
    else:
        request = urllib.request.Request(COLOR_LAB_URL, headers={"User-Agent": "photo-grade-local-reference/1.0"})
        with urllib.request.urlopen(request, timeout=45) as response:
            html = response.read().decode("utf-8")
    entries = color_lab_entries(html)
    add_au_entries(entries, args.au_assets_dir)
    failures = []
    if not args.skip_download:
        def download_one(entry: dict) -> tuple[str, str | None]:
            sample = (args.catalog.parent / entry["sample"]["local_path"]).resolve()
            if sample.is_file() and sample.stat().st_size > 0:
                return entry["id"], None
            try:
                fetch(entry["sample"]["url"], sample)
                return entry["id"], None
            except Exception as exc:
                return entry["id"], str(exc)

        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(download_one, entry) for entry in entries[:44]]
            for future in as_completed(futures):
                item_id, error = future.result()
                if error:
                    failures.append({"id": item_id, "error": error})
    available = 0
    for entry in entries:
        sample = (args.catalog.parent / entry["sample"]["local_path"]).resolve()
        if sample.is_file():
            entry["sample"]["sha256"] = sha256(sample)
            entry["sample"]["bytes"] = sample.stat().st_size
            available += 1
    payload = {
        "schema_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": [COLOR_LAB_URL, AU_URL], "record_count": len(entries),
        "available_sample_count": available, "entries": entries, "failures": failures,
    }
    args.catalog.parent.mkdir(parents=True, exist_ok=True)
    args.catalog.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Cataloged {len(entries)} Panasonic LUT styles; {available} samples available; {len(failures)} download failures")


if __name__ == "__main__":
    main()
