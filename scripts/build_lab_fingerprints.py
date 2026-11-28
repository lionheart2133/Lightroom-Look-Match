#!/usr/bin/env python3
"""Extract CIELAB 3-zone, tone-curve, and 8-hue fingerprints for Nikon & Panasonic reference looks.

Optionally emits labeled contact sheets and compact batch JSON manifests for offline VLM visual annotation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from skimage.color import lab2rgb, rgb2lab

RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS


ROOT = Path(__file__).resolve().parents[1]
NIKON_CATALOG = ROOT / "references" / "nikon-cloud" / "catalog-source.json"
PANASONIC_CATALOG = ROOT / "references" / "panasonic-lut" / "catalog-source.json"
LAB_BASE_OUT = ROOT / "references" / "lab-base.json"
BATCH_DIR = ROOT / "tmp" / "annotation_batches"

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
]


def load_font(size: int, bold: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        *FONT_CANDIDATES,
    ]
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def clean_text(value: str) -> str:
    value = (value or "").replace("创作者的说明", "").strip()
    return re.sub(r"\s+", " ", value)


def _rgb_to_hsv_np(arr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized RGB [0..1] (H,W,3) -> H [0..360), S [0..1], V [0..1]."""
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    cmax = np.max(arr, axis=-1)
    cmin = np.min(arr, axis=-1)
    delta = cmax - cmin

    h = np.zeros_like(cmax)
    nz = delta > 1e-6
    mask_r = nz & (cmax == r)
    mask_g = nz & (cmax == g)
    mask_b = nz & (cmax == b)

    h[mask_r] = (60.0 * (((g[mask_r] - b[mask_r]) / delta[mask_r]) % 6.0))
    h[mask_g] = (60.0 * (((b[mask_g] - r[mask_g]) / delta[mask_g]) + 2.0))
    h[mask_b] = (60.0 * (((r[mask_b] - g[mask_b]) / delta[mask_b]) + 4.0))
    h = np.mod(h, 360.0)

    s = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
    v = cmax
    return h, s, v


def _classify_lab_cast(chroma: float, hue_deg: float) -> str:
    if chroma < 3.5:
        return "中性"
    # CIE Lab hue angle: 0=+a(red/magenta), 90=+b(yellow), 180=-a(green/cyan), 270=-b(blue)
    if hue_deg < 28 or hue_deg >= 342:
        return "偏红橙"
    if hue_deg < 62:
        return "偏暖橙"
    if hue_deg < 102:
        return "偏暖黄"
    if hue_deg < 138:
        return "偏黄绿"
    if hue_deg < 175:
        return "偏冷绿"
    if hue_deg < 222:
        return "偏冷青"
    if hue_deg < 285:
        return "偏冷蓝"
    return "偏紫洋红"


def _lab_to_swatch_hex(target_l: float, a_med: float, b_med: float) -> str:
    # Amplify chromaticity slightly (1.4x) around a readable lightness so swatches are visually distinct
    lab_px = np.array([[[target_l, a_med * 1.4, b_med * 1.4]]], dtype=np.float64)
    rgb = np.clip(lab2rgb(lab_px)[0, 0], 0.0, 1.0)
    r, g, b = (int(round(float(c) * 255.0)) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def _zone_stats(
    L: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
    mask: np.ndarray,
    fallback_low: float,
    fallback_high: float,
    target_swatch_l: float,
) -> dict[str, Any]:
    total = L.size
    if int(np.count_nonzero(mask)) < max(32, int(0.05 * total)):
        lo_val, hi_val = np.percentile(L, [fallback_low, fallback_high])
        if fallback_low == 0:
            mask = L <= hi_val
        elif fallback_high == 100:
            mask = L >= lo_val
        else:
            mask = (L >= lo_val) & (L <= hi_val)

    l_med = float(np.median(L[mask]))
    a_med = float(np.median(a[mask]))
    b_med = float(np.median(b[mask]))
    chroma = math.hypot(a_med, b_med)
    hue_deg = (math.degrees(math.atan2(b_med, a_med)) + 360.0) % 360.0
    return {
        "L_med": round(l_med, 2),
        "a_med": round(a_med, 2),
        "b_med": round(b_med, 2),
        "chroma": round(chroma, 2),
        "hue_deg": round(hue_deg, 1),
        "cast_zh": _classify_lab_cast(chroma, hue_deg),
        "swatch_hex": _lab_to_swatch_hex(target_swatch_l, a_med, b_med),
    }


def compute_lab_fingerprint(image_path: Path) -> dict[str, Any]:
    """Compute CIELAB tone quantiles, 3-zone color casts, and LR 8-hue statistics for an image."""
    with Image.open(image_path) as im:
        orig_w, orig_h = im.size
        rgb = im.convert("RGB")
        rgb.thumbnail((384, 384), RESAMPLE_LANCZOS)
        arr = np.asarray(rgb, dtype=np.float32) / 255.0

    lab = rgb2lab(arr)
    L = lab[..., 0].ravel()
    a = lab[..., 1].ravel()
    b = lab[..., 2].ravel()

    H, S, V = _rgb_to_hsv_np(arr)
    H = H.ravel()
    S = S.ravel()
    V = V.ravel()

    p02, p10, p25, p50, p75, p90, p98 = (
        float(x) for x in np.percentile(L, [2, 10, 25, 50, 75, 90, 98])
    )
    luma_mean = float(np.mean(L))
    luma_std = float(np.std(L))
    black_lift = p02
    highlight_rolloff = 100.0 - p98
    dynamic_spread = p90 - p10
    if dynamic_spread < 42.0:
        contrast_class = "low"
    elif dynamic_spread <= 62.0:
        contrast_class = "medium"
    else:
        contrast_class = "high"

    tone = {
        "p02": round(p02, 2),
        "p10": round(p10, 2),
        "p25": round(p25, 2),
        "p50": round(p50, 2),
        "p75": round(p75, 2),
        "p90": round(p90, 2),
        "p98": round(p98, 2),
        "luma_mean": round(luma_mean, 2),
        "luma_std": round(luma_std, 2),
        "black_lift": round(black_lift, 2),
        "highlight_rolloff": round(highlight_rolloff, 2),
        "dynamic_spread": round(dynamic_spread, 2),
        "contrast_class": contrast_class,
    }

    zones = {
        "shadows": _zone_stats(L, a, b, L < 30.0, 0.0, 25.0, 28.0),
        "midtones": _zone_stats(L, a, b, (L >= 30.0) & (L <= 70.0), 25.0, 75.0, 55.0),
        "highlights": _zone_stats(L, a, b, L > 70.0, 75.0, 100.0, 82.0),
    }

    chromatic = (S > 0.10) & (V > 0.08)
    chrom_count = int(np.count_nonzero(chromatic))
    chromatic_ratio = float(chrom_count / max(1, L.size))
    sat_mean = float(np.mean(S))
    sat_p90 = float(np.percentile(S, 90))
    is_monochrome = bool(chromatic_ratio < 0.04 or sat_p90 < 0.10)

    if chrom_count > 0:
        rad = np.deg2rad(H[chromatic])
        w = S[chromatic]
        w_sum = float(np.sum(w)) or 1.0
        sin_m = float(np.sum(w * np.sin(rad)) / w_sum)
        cos_m = float(np.sum(w * np.cos(rad)) / w_sum)
        circ_hue = (math.degrees(math.atan2(sin_m, cos_m)) + 360.0) % 360.0
        dominant_hue_deg: float | None = round(circ_hue, 1)
    else:
        dominant_hue_deg = None

    hue_defs = [
        ("red", lambda h: (h >= 345.0) | (h < 15.0)),
        ("orange", lambda h: (h >= 15.0) & (h < 42.0)),
        ("yellow", lambda h: (h >= 42.0) & (h < 72.0)),
        ("green", lambda h: (h >= 72.0) & (h < 155.0)),
        ("aqua", lambda h: (h >= 155.0) & (h < 198.0)),
        ("blue", lambda h: (h >= 198.0) & (h < 255.0)),
        ("purple", lambda h: (h >= 255.0) & (h < 295.0)),
        ("magenta", lambda h: (h >= 295.0) & (h < 345.0)),
    ]
    hues_8: dict[str, dict[str, float]] = {}
    h_chrom = H[chromatic]
    s_chrom = S[chromatic]
    l_chrom = L[chromatic]
    for key, pred in hue_defs:
        if chrom_count == 0:
            hues_8[key] = {"share": 0.0, "median_sat": 0.0, "median_luma": 0.0}
            continue
        m = pred(h_chrom)
        cnt = int(np.count_nonzero(m))
        if cnt == 0:
            hues_8[key] = {"share": 0.0, "median_sat": 0.0, "median_luma": 0.0}
        else:
            hues_8[key] = {
                "share": round(cnt / chrom_count, 4),
                "median_sat": round(float(np.median(s_chrom[m])), 3),
                "median_luma": round(float(np.median(l_chrom[m])), 2),
            }

    return {
        "width": orig_w,
        "height": orig_h,
        "tone": tone,
        "zones": zones,
        "color_summary": {
            "chromatic_ratio": round(chromatic_ratio, 4),
            "sat_mean": round(sat_mean, 3),
            "sat_p90": round(sat_p90, 3),
            "is_monochrome": is_monochrome,
            "dominant_hue_deg": dominant_hue_deg,
        },
        "hues_8": hues_8,
    }


def load_all_entries() -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []

    nikon_src = json.loads(NIKON_CATALOG.read_text(encoding="utf-8"))
    for entry in nikon_src["entries"]:
        filename = Path(entry["sample"]["local_path"]).name
        rel_sample = f"assets/nikon-cloud/samples/{filename}"
        abs_sample = ROOT / rel_sample
        if not abs_sample.is_file():
            raise FileNotFoundError(f"Missing Nikon sample: {abs_sample}")
        fp = compute_lab_fingerprint(abs_sample)
        records.append({
            "id": entry["id"],
            "library": "nikon",
            "library_label": "Nikon Imaging Cloud",
            "name": entry["name"],
            "creator": entry["photographer"],
            "public_date": entry.get("public_date"),
            "source_page": entry["source_page"],
            "sample_path": rel_sample,
            "sample_sha256": entry["sample"].get("sha256") or hashlib.sha256(abs_sample.read_bytes()).hexdigest(),
            "sample_kind": "official_still",
            "evidence_weight": 1.0,
            "official_description": clean_text(entry.get("official_description", "")),
            "base_profile": entry.get("picture_control", {}).get("baseName") or "FLEXIBLE COLOR",
            "picture_control_name": entry.get("picture_control_name"),
            "picture_control_reference": entry.get("picture_control", {}),
            "camera": entry.get("camera"),
            "lens": entry.get("lens"),
            "lab_fingerprint": fp,
        })

    pana_src = json.loads(PANASONIC_CATALOG.read_text(encoding="utf-8"))
    weight_map = {
        "official_after_image": 0.95,
        "official_display_image": 0.85,
        "official_example_video_thumbnail": 0.65,
    }
    for entry in pana_src["entries"]:
        filename = Path(entry["sample"]["local_path"]).name
        rel_sample = f"assets/panasonic-lut/samples/{filename}"
        abs_sample = ROOT / rel_sample
        if not abs_sample.is_file():
            raise FileNotFoundError(f"Missing Panasonic sample: {abs_sample}")
        kind = entry["sample"]["kind"]
        fp = compute_lab_fingerprint(abs_sample)
        records.append({
            "id": entry["id"],
            "library": "panasonic",
            "library_label": "Panasonic LUMIX LUT",
            "name": entry["name"],
            "creator": entry["creator"],
            "group": entry.get("group"),
            "source_page": entry["source_page"],
            "sample_path": rel_sample,
            "sample_sha256": entry["sample"].get("sha256") or hashlib.sha256(abs_sample.read_bytes()).hexdigest(),
            "sample_kind": kind,
            "evidence_weight": weight_map.get(kind, 0.8),
            "official_description": clean_text(entry.get("official_description", "")),
            "base_profile": entry.get("base_profile"),
            "lab_fingerprint": fp,
        })

    return records


def _summarize_lab(fp: dict[str, Any]) -> dict[str, Any]:
    t = fp["tone"]
    z = fp["zones"]
    cs = fp["color_summary"]
    top_hues = sorted(
        ((k, v["share"], v["median_sat"]) for k, v in fp["hues_8"].items() if v["share"] > 0.03),
        key=lambda x: -x[1],
    )[:3]
    return {
        "size": f"{fp['width']}x{fp['height']}",
        "contrast": t["contrast_class"],
        "luma_p02_p50_p98": [t["p02"], t["p50"], t["p98"]],
        "black_lift": t["black_lift"],
        "highlight_rolloff": t["highlight_rolloff"],
        "dynamic_spread": t["dynamic_spread"],
        "is_monochrome": cs["is_monochrome"],
        "sat_mean": cs["sat_mean"],
        "sat_p90": cs["sat_p90"],
        "shadows": f"{z['shadows']['cast_zh']}(c={z['shadows']['chroma']},h={z['shadows']['hue_deg']})",
        "midtones": f"{z['midtones']['cast_zh']}(c={z['midtones']['chroma']},h={z['midtones']['hue_deg']})",
        "highlights": f"{z['highlights']['cast_zh']}(c={z['highlights']['chroma']},h={z['highlights']['hue_deg']})",
        "top_hues": [{"hue": k, "share": s, "sat": ms} for k, s, ms in top_hues],
    }


def _draw_box(draw: ImageDraw.ImageDraw, xy: list[int], radius: int = 8, fill: str | None = None, outline: str | None = None, width: int = 1) -> None:
    if hasattr(draw, "rounded_rectangle"):
        draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)
    else:
        draw.rectangle(xy, fill=fill, outline=outline, width=width)


def _contain_image(im: Image.Image, box_size: tuple[int, int]) -> Image.Image:
    out = im.convert("RGB")
    out.thumbnail(box_size, RESAMPLE_LANCZOS)
    return out


def _truncate_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> str:
    if draw.textlength(text, font=font) <= max_w:
        return text
    while len(text) > 1 and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text + "…"


def render_batch_sheet(items: list[tuple[int, dict[str, Any]]], out_path: Path, title: str) -> None:
    cols, rows = 4, 5
    tile_w, tile_h = 360, 340
    margin = 14
    header_h = 46
    width = cols * tile_w + (cols + 1) * margin
    actual_rows = max(1, math.ceil(len(items) / cols))
    height = header_h + actual_rows * tile_h + (actual_rows + 1) * margin

    canvas = Image.new("RGB", (width, height), "#18181C")
    draw = ImageDraw.Draw(canvas)
    f_title = load_font(20, bold=True)
    f_head = load_font(14, bold=True)
    f_sub = load_font(12, bold=False)
    f_small = load_font(11, bold=False)

    draw.text((margin, 12), title, fill="#F4F4F5", font=f_title)

    for idx, (tile_no, rec) in enumerate(items):
        r, c = divmod(idx, cols)
        x0 = margin + c * (tile_w + margin)
        y0 = header_h + margin + r * (tile_h + margin)
        _draw_box(draw, [x0, y0, x0 + tile_w, y0 + tile_h], radius=8, fill="#242429", outline="#383842", width=1)

        lib_color = "#3B82F6" if rec["library"] == "nikon" else "#F59E0B"
        lib_tag = "Nikon" if rec["library"] == "nikon" else "LUMIX"
        badge = f"#{tile_no} [{lib_tag}]"
        draw.text((x0 + 8, y0 + 7), badge, fill=lib_color, font=f_head)
        name_x = x0 + 8 + int(draw.textlength(badge + " ", font=f_head))
        name_txt = _truncate_text(draw, rec["name"], f_head, x0 + tile_w - 10 - name_x)
        draw.text((name_x, y0 + 7), name_txt, fill="#FFFFFF", font=f_head)

        sub_line = f"{rec['creator']} | {rec['id'][:14]}"
        if rec["sample_kind"] == "official_example_video_thumbnail":
            sub_line += " [视频缩略图]"
        draw.text((x0 + 8, y0 + 27), _truncate_text(draw, sub_line, f_sub, tile_w - 16), fill="#A1A1AA", font=f_sub)

        img_box_w, img_box_h = tile_w - 16, 232
        img_x, img_y = x0 + 8, y0 + 48
        draw.rectangle([img_x, img_y, img_x + img_box_w, img_y + img_box_h], fill="#111114")
        with Image.open(ROOT / rec["sample_path"]) as sim:
            contained = _contain_image(sim, (img_box_w, img_box_h))
        paste_x = img_x + (img_box_w - contained.width) // 2
        paste_y = img_y + (img_box_h - contained.height) // 2
        canvas.paste(contained, (paste_x, paste_y))

        # 3-zone Lab color swatches + casts
        fp = rec["lab_fingerprint"]
        zones = fp["zones"]
        sw_y = img_y + img_box_h + 8
        sw_w = (tile_w - 28) // 3
        for zi, (zk, zlabel) in enumerate([("shadows", "暗"), ("midtones", "中"), ("highlights", "高")]):
            sx = x0 + 8 + zi * (sw_w + 6)
            zdata = zones[zk]
            _draw_box(draw, [sx, sw_y, sx + 22, sw_y + 20], radius=4, fill=zdata["swatch_hex"], outline="#52525B")
            draw.text((sx + 26, sw_y + 2), f"{zlabel}:{zdata['cast_zh']}", fill="#E4E4E7", font=f_small)

        t = fp["tone"]
        mono = " | 黑白" if fp["color_summary"]["is_monochrome"] else ""
        stat_line = f"反差:{t['contrast_class']} 抬黑:{t['black_lift']:.1f} 滚落:{t['highlight_rolloff']:.1f} 均饱和:{fp['color_summary']['sat_mean']:.2f}{mono}"
        draw.text((x0 + 8, sw_y + 26), _truncate_text(draw, stat_line, f_small, tile_w - 16), fill="#D4D4D8", font=f_small)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=90)


def emit_annotation_batches(records: list[dict[str, Any]], n_batches: int = 5) -> None:
    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    total = len(records)
    chunk_size = math.ceil(total / n_batches)

    for bi in range(n_batches):
        chunk = records[bi * chunk_size : (bi + 1) * chunk_size]
        if not chunk:
            continue
        bnum = bi + 1
        manifest = []
        numbered: list[tuple[int, dict[str, Any]]] = []
        for idx, rec in enumerate(chunk, 1):
            numbered.append((idx, rec))
            manifest.append({
                "tile_no": idx,
                "id": rec["id"],
                "library": rec["library"],
                "name": rec["name"],
                "creator": rec["creator"],
                "sample_kind": rec["sample_kind"],
                "base_profile": rec.get("base_profile"),
                "official_description": rec["official_description"],
                "lab_summary": _summarize_lab(rec["lab_fingerprint"]),
            })
        input_path = BATCH_DIR / f"batch_{bnum}_input.json"
        input_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        s1 = numbered[:20]
        s2 = numbered[20:]
        render_batch_sheet(s1, BATCH_DIR / f"batch_{bnum}_sheet_1.jpg", f"Batch {bnum} Sheet 1 (Tiles 1-{len(s1)})")
        if s2:
            render_batch_sheet(s2, BATCH_DIR / f"batch_{bnum}_sheet_2.jpg", f"Batch {bnum} Sheet 2 (Tiles 21-{20 + len(s2)})")
        print(f"Batch {bnum}: {len(chunk)} records -> {input_path.name}, sheet_1 ({len(s1)}), sheet_2 ({len(s2)})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emit-annotation-batches", action="store_true", help="Emit 5 batch manifests and contact sheets for offline VLM annotation.")
    args = parser.parse_args()

    records = load_all_entries()
    payload = {
        "schema_version": 2,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "record_count": len(records),
        "nikon_count": sum(1 for r in records if r["library"] == "nikon"),
        "panasonic_count": sum(1 for r in records if r["library"] == "panasonic"),
        "records": records,
    }
    LAB_BASE_OUT.parent.mkdir(parents=True, exist_ok=True)
    LAB_BASE_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(records)} Lab fingerprints ({payload['nikon_count']} Nikon + {payload['panasonic_count']} Panasonic) -> {LAB_BASE_OUT}")

    if args.emit_annotation_batches:
        emit_annotation_batches(records, n_batches=5)


if __name__ == "__main__":
    main()
