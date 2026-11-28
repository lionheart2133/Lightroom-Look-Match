#!/usr/bin/env python3
"""Export sanitized public discovery index, public annotations, and Chinese catalog for GitHub."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
FULL_INDEX = ROOT / "references" / "style-index-v2.json"
PUBLIC_INDEX = ROOT / "references" / "public-style-index-v2.json"
PUBLIC_ANNOTATIONS = ROOT / "references" / "public-annotations.json"
PUBLIC_CATALOG_MD = ROOT / "references" / "catalog.md"


def sanitize_analysis(ca: dict[str, Any]) -> dict[str, Any]:
    cleaned = dict(ca)
    cleaned.pop("official_description_zh", None)
    return cleaned


def write_sanitized_catalog_md(records: list[dict[str, Any]], out_path: Path) -> None:
    nikon = [r for r in records if r["library"] == "nikon"]
    pana = [r for r in records if r["library"] == "panasonic"]

    lines: list[str] = [
        "# Lightroom Look Match 仿色参考目录",
        "",
        f"共收录 **{len(records)}** 套公开风格参考（Nikon Imaging Cloud **{len(nikon)}** 套 + Panasonic LUMIX LUT **{len(pana)}** 套）。",
        "",
        "> 版权与溯源声明：以下文字均为非官方 Lightroom Classic 工作流解读，配方 / LUT 名称与官方链接仅用于识别与溯源；官方展示样张、完整官方说明、机内参数与签名 URL 均不随公开仓库分发。",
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
            moods = " / ".join(ca.get("mood_tags", [])[:4])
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
            kind_note = " [官方视频缩略图]" if r.get("sample_kind") == "official_example_video_thumbnail" else ""
            moods = " / ".join(ca.get("mood_tags", [])[:4])
            lines.append(
                f"- **{r['name']}** — {r['creator']} (`{r['id']}`){kind_note} [{moods}] — {ca['summary_zh']} ([来源]({r['source_page']}))"
            )
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=FULL_INDEX)
    p.add_argument("--public-index", type=Path, default=PUBLIC_INDEX)
    p.add_argument("--public-annotations", type=Path, default=PUBLIC_ANNOTATIONS)
    p.add_argument("--catalog", type=Path, default=PUBLIC_CATALOG_MD)
    args = p.parse_args()

    full = json.loads(args.input.read_text(encoding="utf-8"))
    public_records: list[dict[str, Any]] = []
    public_annotations: dict[str, dict[str, Any]] = {}

    for rec in full["records"]:
        rec_id = rec["id"]
        ca = sanitize_analysis(rec["colorist_analysis"])
        public_annotations[rec_id] = ca

        pub_item: dict[str, Any] = {
            "id": rec_id,
            "library": rec["library"],
            "library_label": rec["library_label"],
            "name": rec["name"],
            "creator": rec["creator"],
            "source_page": rec["source_page"],
            "sample_kind": rec["sample_kind"],
            "evidence_weight": rec["evidence_weight"],
            "sample_path": rec["sample_path"],
            "colorist_analysis": ca,
        }
        if rec.get("group"):
            pub_item["group"] = rec["group"]
        if rec.get("public_date"):
            pub_item["public_date"] = rec["public_date"]
        public_records.append(pub_item)

    public_payload = {
        "schema_version": 2,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "record_count": len(public_records),
        "nikon_count": sum(1 for r in public_records if r["library"] == "nikon"),
        "panasonic_count": sum(1 for r in public_records if r["library"] == "panasonic"),
        "notice": (
            "脱敏公开发现索引：仅保留非官方中文 Lightroom 工作流解读、配方/LUT 名称及官方来源链接。"
            "不包含官方展示样张图片、官方完整说明文本、机内参数、相机元数据、文件哈希或带签名 URL。"
        ),
        "records": public_records,
    }
    args.public_index.parent.mkdir(parents=True, exist_ok=True)
    args.public_index.write_text(json.dumps(public_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.public_annotations.write_text(json.dumps(public_annotations, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_sanitized_catalog_md(public_records, args.catalog)
    print(f"Exported {len(public_records)} sanitized public records -> {args.public_index}")
    print(f"Exported {len(public_annotations)} sanitized annotations -> {args.public_annotations}")
    print(f"Updated sanitized catalog -> {args.catalog}")


if __name__ == "__main__":
    main()
