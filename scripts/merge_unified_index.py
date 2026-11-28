#!/usr/bin/env python3
"""Merge CIELAB fingerprints with VLM colorist annotations into style-index-v2.json and catalog.md."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
LAB_BASE = ROOT / "references" / "lab-base.json"
ANNOTATIONS_DIR = ROOT / "references" / "annotations"
PUBLIC_ANNOTATIONS = ROOT / "references" / "public-annotations.json"
OUT_INDEX = ROOT / "references" / "style-index-v2.json"
OUT_CATALOG_MD = ROOT / "references" / "catalog.md"

REQUIRED_STR_FIELDS = ("summary_zh", "official_description_zh", "curve_style", "skin_handling", "best_for", "avoid_when")
REQUIRED_LIST_FIELDS = ("color_relationships", "mood_tags", "scene_tags", "keywords_bi")
REQUIRED_SMH_KEYS = ("shadows", "midtones", "highlights")
REQUIRED_LR_KEYS = ("tone_curve", "color_grading", "hsl", "mask_hint")


def validate_annotation(rec_id: str, ann: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(ann, dict):
        return [f"{rec_id}: annotation is not a dict"]
    for k in REQUIRED_STR_FIELDS:
        v = ann.get(k)
        if not isinstance(v, str) or not v.strip():
            errors.append(f"{rec_id}: missing/empty string '{k}'")
    for k in REQUIRED_LIST_FIELDS:
        v = ann.get(k)
        if not isinstance(v, list) or len(v) == 0 or any(not isinstance(x, str) or not x.strip() for x in v):
            errors.append(f"{rec_id}: missing/empty string list '{k}'")
    smh = ann.get("shadow_mid_high")
    if not isinstance(smh, dict):
        errors.append(f"{rec_id}: missing dict 'shadow_mid_high'")
    else:
        for sk in REQUIRED_SMH_KEYS:
            sv = smh.get(sk)
            if not isinstance(sv, str) or not sv.strip():
                errors.append(f"{rec_id}: missing/empty 'shadow_mid_high.{sk}'")
    lrs = ann.get("lightroom_strategy")
    if not isinstance(lrs, dict):
        errors.append(f"{rec_id}: missing dict 'lightroom_strategy'")
    else:
        for lk in REQUIRED_LR_KEYS:
            lv = lrs.get(lk)
            if not isinstance(lv, str) or not lv.strip():
                errors.append(f"{rec_id}: missing/empty 'lightroom_strategy.{lk}'")
    return errors


def load_annotations() -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    files = sorted(ANNOTATIONS_DIR.glob("batch_*.json")) if ANNOTATIONS_DIR.is_dir() else []
    custom_ann = ANNOTATIONS_DIR / "custom.json"
    if custom_ann.is_file():
        files.append(custom_ann)
    if files:
        for fp in files:
            data = json.loads(fp.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(f"{fp} must be a JSON object mapping id -> annotation")
            for rec_id, ann in data.items():
                if rec_id in merged:
                    raise ValueError(f"Duplicate annotation id '{rec_id}' in {fp}")
                merged[rec_id] = ann
        return merged

    if PUBLIC_ANNOTATIONS.is_file():
        data = json.loads(PUBLIC_ANNOTATIONS.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{PUBLIC_ANNOTATIONS} must be a JSON object mapping id -> annotation")
        return data

    raise FileNotFoundError(f"No batch_*.json in {ANNOTATIONS_DIR} and missing {PUBLIC_ANNOTATIONS}")


def write_catalog_md(records: list[dict[str, Any]]) -> None:
    nikon = [r for r in records if r["library"] == "nikon"]
    pana = [r for r in records if r["library"] == "panasonic"]

    lines: list[str] = [
        "# Lightroom Look Match 统一仿色参考目录",
        "",
        f"共收录 **{len(records)}** 套参考样张（Nikon Imaging Cloud **{len(nikon)}** 套 + Panasonic LUMIX LUT **{len(pana)}** 套）。",
        "",
        "> 版权与溯源声明：`official_description` 为官方原始说明；`colorist_analysis` 与 `lab_fingerprint` 为本技能的离线视觉/量化工作流分析，仅作 Lightroom 仿色参考，不代表尼康、松下或原作者的官方定性，亦不可将 NP3 / V-Log 数值直接机械复制到 Lightroom。",
        "",
        "## 一、Nikon Imaging Cloud 配方（按创作者分组）",
        "",
    ]

    by_creator: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in nikon:
        by_creator[r["creator"]].append(r)

    for creator in sorted(by_creator, key=str.casefold):
        lines.append(f"### {creator}")
        lines.append("")
        for r in sorted(by_creator[creator], key=lambda x: x["name"].casefold()):
            ca = r["colorist_analysis"]
            moods = " / ".join(ca["mood_tags"][:4])
            lines.append(
                f"- **{r['name']}** (`{r['id']}`) [{moods}] — {ca['summary_zh']} ([来源]({r['source_page']}))"
            )
        lines.append("")

    lines.extend([
        "## 二、Panasonic LUMIX LUT（按分组与创作者）",
        "",
    ])
    by_group: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in pana:
        by_group[r.get("group") or "other"].append(r)

    for grp in sorted(by_group):
        lines.append(f"### {grp}")
        lines.append("")
        for r in by_group[grp]:
            ca = r["colorist_analysis"]
            kind_note = " ⚠️视频缩略图" if r["sample_kind"] == "official_example_video_thumbnail" else ""
            moods = " / ".join(ca["mood_tags"][:4])
            lines.append(
                f"- **{r['name']}** — {r['creator']} (`{r['id']}`){kind_note} [{moods}] — {ca['summary_zh']} ([来源]({r['source_page']}))"
            )
        lines.append("")

    OUT_CATALOG_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    if not LAB_BASE.is_file():
        print(f"ERROR: Missing {LAB_BASE}", file=sys.stderr)
        return 1

    base = json.loads(LAB_BASE.read_text(encoding="utf-8"))
    annotations = load_annotations()

    base_records = base.get("records", [])
    errors: list[str] = []
    merged_records: list[dict[str, Any]] = []

    for rec in base_records:
        rec_id = rec["id"]
        sample_abs = ROOT / rec["sample_path"]
        if not sample_abs.is_file():
            errors.append(f"{rec_id}: missing sample file {rec['sample_path']}")
        ann = annotations.get(rec_id)
        if ann is None:
            errors.append(f"{rec_id}: missing annotation")
            continue
        ann_copy = dict(ann)
        if not str(ann_copy.get("official_description_zh", "")).strip():
            ann_copy["official_description_zh"] = rec.get("official_description") or rec.get("name", "")
        errors.extend(validate_annotation(rec_id, ann_copy))
        merged_rec = dict(rec)
        merged_rec["colorist_analysis"] = ann_copy
        merged_records.append(merged_rec)

    if errors:
        print(f"VALIDATION FAILED with {len(errors)} error(s):", file=sys.stderr)
        for e in errors[:40]:
            print("  -", e, file=sys.stderr)
        if len(errors) > 40:
            print(f"  ... and {len(errors) - 40} more", file=sys.stderr)
        return 1

    out_payload = {
        "schema_version": 2,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "record_count": len(merged_records),
        "nikon_count": sum(1 for r in merged_records if r["library"] == "nikon"),
        "panasonic_count": sum(1 for r in merged_records if r["library"] == "panasonic"),
        "provenance_notice": (
            "official_description and base_profile/picture_control_reference are source metadata; "
            "lab_fingerprint and colorist_analysis are non-official Lightroom Classic workflow analyses "
            "derived from the display samples and descriptions."
        ),
        "records": merged_records,
    }
    OUT_INDEX.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_catalog_md(merged_records)
    print(f"Merged {len(merged_records)} records ({out_payload['nikon_count']} Nikon + {out_payload['panasonic_count']} Panasonic) -> {OUT_INDEX}")
    print(f"Generated catalog -> {OUT_CATALOG_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
