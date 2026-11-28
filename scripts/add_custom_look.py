#!/usr/bin/env python3
"""Register a custom reference photo into references/custom-index.json with Lab fingerprints."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from build_lab_fingerprints import compute_lab_fingerprint


ROOT = Path(__file__).resolve().parents[1]
CUSTOM_ASSETS = ROOT / "assets" / "custom"
CUSTOM_INDEX = ROOT / "references" / "custom-index.json"


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip()).strip("-").lower()
    return s or f"custom-{datetime.now().strftime('%Y%m%d%H%M%S')}"


def split_tags(raw: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,，、/|]+", raw or "") if x.strip()]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--image", required=True, type=Path, help="Path to reference JPG/PNG image")
    p.add_argument("--name", required=True, help="Display name for this look")
    p.add_argument("--creator", default="自备参考", help="Photographer or source attribution")
    p.add_argument("--mood-tags", default="自定义,风格参考", help="Comma-separated mood tags")
    p.add_argument("--scene-tags", default="通用", help="Comma-separated scene tags")
    p.add_argument("--keywords", default="", help="Extra bilingual search keywords")
    p.add_argument("--notes", default="", help="Colorist notes / intended Lightroom traits")
    p.add_argument("--id", default="", help="Optional custom ID (auto-generated if omitted)")
    args = p.parse_args()

    src = args.image.resolve()
    if not src.is_file():
        raise SystemExit(f"Image not found: {src}")

    CUSTOM_ASSETS.mkdir(parents=True, exist_ok=True)
    if src.parent.resolve() != CUSTOM_ASSETS.resolve():
        dest = CUSTOM_ASSETS / src.name
        if dest.exists() and dest.read_bytes() != src.read_bytes():
            dest = CUSTOM_ASSETS / f"{src.stem}_{datetime.now().strftime('%Y%m%d%H%M%S')}{src.suffix}"
        if not dest.exists():
            shutil.copy2(src, dest)
    else:
        dest = src

    rel_path = f"assets/custom/{dest.name}"
    sha = hashlib.sha256(dest.read_bytes()).hexdigest()
    fp = compute_lab_fingerprint(dest)

    rec_id = args.id.strip() or f"custom-{slugify(args.name)}-{sha[:8]}"
    moods = split_tags(args.mood_tags) or ["自定义"]
    scenes = split_tags(args.scene_tags) or ["通用"]
    kw = split_tags(args.keywords) or [*moods, *scenes]
    notes = args.notes.strip() or f"用户自备参考样张：{args.name}"

    z = fp["zones"]
    t = fp["tone"]
    curve_guess = f"{t['contrast_class']}反差" + ("；微抬黑" if t["black_lift"] >= 7.5 else "")
    record = {
        "id": rec_id,
        "library": "custom",
        "library_label": "Custom Reference",
        "name": args.name.strip(),
        "creator": args.creator.strip(),
        "source_page": "local://assets/custom",
        "sample_path": rel_path,
        "sample_sha256": sha,
        "sample_kind": "custom_reference",
        "evidence_weight": 1.0,
        "official_description": notes,
        "base_profile": "Custom",
        "lab_fingerprint": fp,
        "colorist_analysis": {
            "summary_zh": notes,
            "official_description_zh": notes,
            "shadow_mid_high": {
                "shadows": f"暗部{z['shadows']['cast_zh']}（chroma {z['shadows']['chroma']}）",
                "midtones": f"中间调{z['midtones']['cast_zh']}（chroma {z['midtones']['chroma']}）",
                "highlights": f"高光{z['highlights']['cast_zh']}（chroma {z['highlights']['chroma']}）",
            },
            "curve_style": curve_guess,
            "color_relationships": [
                f"暗部{z['shadows']['cast_zh']}",
                f"高光{z['highlights']['cast_zh']}",
            ],
            "skin_handling": "结合目标原片肤色保护判断",
            "mood_tags": moods,
            "scene_tags": scenes,
            "keywords_bi": kw,
            "best_for": f"适用于{'、'.join(scenes)}等需要参考 {args.name} 色调的场景。",
            "avoid_when": "原片光比或主色方向与参考图明显冲突时谨慎套用。",
            "lightroom_strategy": {
                "tone_curve": f"参考 {curve_guess}（p02={t['p02']}, p98={t['p98']}）调节曲线。",
                "color_grading": f"阴影向 {z['shadows']['cast_zh']}、高光向 {z['highlights']['cast_zh']} 引导。",
                "hsl": "结合原片主色与参考样张色相分布做 HSL 分区微调。",
                "mask_hint": "按需使用 subject/sky/background 原生蒙版分离主体与环境。",
            },
        },
    }

    if CUSTOM_INDEX.is_file():
        payload = json.loads(CUSTOM_INDEX.read_text(encoding="utf-8"))
        records = [r for r in payload.get("records", []) if r.get("id") != rec_id]
    else:
        records = []
    records.append(record)
    out = {
        "schema_version": 2,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "record_count": len(records),
        "records": records,
    }
    CUSTOM_INDEX.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_INDEX.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Registered custom look '{args.name}' ({rec_id}) -> {CUSTOM_INDEX}")


if __name__ == "__main__":
    main()
