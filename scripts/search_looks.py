#!/usr/bin/env python3
"""Hybrid style search & labeled Contact Sheet generator for Nikon, Panasonic, and Custom reference looks."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from build_lab_fingerprints import compute_lab_fingerprint, load_font


ROOT = Path(__file__).resolve().parents[1]
STYLE_INDEX = ROOT / "references" / "style-index-v2.json"
PUBLIC_STYLE_INDEX = ROOT / "references" / "public-style-index-v2.json"
CUSTOM_INDEX = ROOT / "references" / "custom-index.json"
DEFAULT_SHEET = ROOT / "tmp" / "contact_sheet_latest.jpg"

RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS

SYNONYMS: dict[str, list[str]] = {
    "电影": ["电影感", "cinematic", "filmic", "movie", "cine", "cinema", "blockbuster", "红厂", "red"],
    "胶片": ["复古", "怀旧", "film", "vintage", "analog", "kodak", "柯达", "fuji", "富士", "颗粒", "负片", "反转片"],
    "复古": ["胶片", "怀旧", "vintage", "retro", "nostalg", "old"],
    "日系": ["清新", "空气感", "透明感", "富士", "小清新", "清淡", "滨田", "japanese", "airy"],
    "清新": ["通透", "透明感", "清透", "明快", "澄澈", "日系", "清爽", "clean"],
    "通透": ["清新", "清透", "干净", "clear", "crisp"],
    "冷调": ["冷色", "冷峻", "清冷", "青蓝", "cool", "cold", "teal", "blue", "cyan"],
    "青橙": ["teal", "orange", "t&o", "橙青", "冷暖对比", "电影青"],
    "暖调": ["温暖", "暖色", "金黄", "琥珀", "日落", "夕阳", "warm", "golden", "amber", "sunset"],
    "落日": ["夕阳", "日落", "黄昏", "黄金时刻", "sunset", "dusk", "golden hour"],
    "黑金": ["dark gold", "black gold", "奢华", "暗金", "高反差暖"],
    "人像": ["人物", "肤色", "肖像", "少女", "模特", "portrait", "skin"],
    "扫街": ["街头", "街拍", "纪实", "城市", "street", "documentary", "snapshot"],
    "街头": ["扫街", "街拍", "城市", "纪实", "street", "urban"],
    "夜景": ["夜间", "夜色", "蓝调时刻", "霓虹", "低光", "night", "neon", "blue hour"],
    "赛博": ["霓虹", "cyber", "cyberpunk", "紫青", "洋红", "夜景"],
    "森林": ["树林", "植物", "绿意", "林间", "forest", "green", "woodland"],
    "自然": ["风景", "森林", "植物", "户外", "山川", "nature", "landscape"],
    "风景": ["自然", "风光", "山海", "旅行", "landscape", "scenic"],
    "黑白": ["黑白色", "灰阶", "单色", "monochrome", "b&w", "bw", "achromic", "noir"],
    "褪色": ["抬黑", "低对比", "雾感", "matte", "faded", "pastel", "柔和"],
    "低饱和": ["克制", "淡雅", "性冷淡", "muted", "desaturated", "low saturation"],
    "高反差": ["强对比", "硬朗", "锐利", "戏剧", "dramatic", "punchy", "high contrast", "gritty"],
    "柔和": ["低对比", "柔美", "梦幻", "细腻", "温柔", "粉彩", "soft", "gentle", "pastel"],
    "情绪": ["忧郁", "氛围感", "内省", "故事感", "moody", "emotional", "melancholy"],
    "漂白": ["bleach", "bypass", "银盐保留", "金属感", "粗粝"],
    "暗调": ["低调", "深沉", "黑色电影", "dark", "low key", "noir", "moody"],
    "鲜艳": ["浓郁", "生动", "活力", "高饱和", "vivid", "vibrant", "rich"],
    "建筑": ["城市", "工业", "几何", "线条", "architecture", "urban"],
    "室内": ["咖啡馆", "窗光", "家居", "静物", "indoor", "cafe"],
    "富士": ["fuji", "classic chrome", "nc", "classic neg", "pro400h", "日系"],
    "柯达": ["kodak", "portra", "gold", "2383", "暖调胶片"],
    "电影青": ["cine", "teal", "cyan", "青绿", "王家卫"],
}

MONO_QUERY_TERMS = ("黑白", "黑白色", "灰阶", "单色", "monochrome", "b&w", "bw", "achromic", "noir")
DARK_QUERY_TERMS = ("暗调", "夜景", "黑色电影", "黑金", "低调", "dark", "night", "noir", "moody", "low key")
HIGH_KEY_QUERY_TERMS = ("明亮", "日系", "清新", "通透", "过曝", "空气感", "airy", "bright", "high key", "pastel")


def tokenize(query: str) -> list[str]:
    q = (query or "").strip()
    if not q:
        return []
    base = [x.lower() for x in re.findall(r"[\w&+-]+|[\u4e00-\u9fff]{1,4}", q)]
    expanded = list(base)
    qlow = q.lower()
    for concept, syns in SYNONYMS.items():
        if concept in qlow or any(s.lower() in qlow for s in syns):
            expanded.extend([concept.lower(), *(s.lower() for s in syns)])
    return list(dict.fromkeys(x for x in expanded if len(x) >= 1))


def load_records(library: str, index_override: Path | None = None) -> tuple[list[dict[str, Any]], str]:
    records: list[dict[str, Any]] = []
    source_mode = "none"
    if index_override is not None:
        if not index_override.is_file():
            raise FileNotFoundError(f"Index not found: {index_override}")
        data = json.loads(index_override.read_text(encoding="utf-8"))
        records.extend(data.get("records", []))
        source_mode = index_override.name
    elif STYLE_INDEX.is_file():
        data = json.loads(STYLE_INDEX.read_text(encoding="utf-8"))
        records.extend(data.get("records", []))
        source_mode = "local_full"
    elif PUBLIC_STYLE_INDEX.is_file():
        data = json.loads(PUBLIC_STYLE_INDEX.read_text(encoding="utf-8"))
        records.extend(data.get("records", []))
        source_mode = "public_fallback"
    if CUSTOM_INDEX.is_file():
        cdata = json.loads(CUSTOM_INDEX.read_text(encoding="utf-8"))
        records.extend(cdata.get("records", []))
    if library != "all":
        records = [r for r in records if r.get("library") == library]
    return records, source_mode


def text_score(rec: dict[str, Any], query: str, q_tokens: list[str]) -> tuple[float, list[str], bool]:
    if not query.strip():
        return 0.0, [], False

    ca = rec.get("colorist_analysis", {})
    smh = ca.get("shadow_mid_high", {})
    fields = {
        "name": rec.get("name", ""),
        "creator": rec.get("creator", ""),
        "tags": " ".join(ca.get("mood_tags", []) + ca.get("scene_tags", []) + ca.get("keywords_bi", [])),
        "summary": " ".join([
            ca.get("summary_zh", ""),
            ca.get("curve_style", ""),
            smh.get("shadows", ""),
            smh.get("midtones", ""),
            smh.get("highlights", ""),
            " ".join(ca.get("color_relationships", [])),
        ]),
        "use": " ".join([ca.get("best_for", ""), ca.get("skin_handling", "")]),
        "official": " ".join([ca.get("official_description_zh", ""), rec.get("official_description", "")]),
    }
    weights = {"name": 9.0, "creator": 8.0, "tags": 6.0, "summary": 3.5, "use": 2.5, "official": 1.5}

    total = 0.0
    hits: list[str] = []
    qlow = query.lower().strip()
    exact_match = False

    if qlow and (qlow in fields["name"].lower() or qlow in fields["creator"].lower()):
        total += 35.0
        hits.append("精确名称/作者")
        exact_match = True

    joined_all = " ".join(fields.values()).lower()
    for concept, syns in SYNONYMS.items():
        c_low = concept.lower()
        if c_low in qlow or any(s.lower() in qlow for s in syns):
            if any(cand.lower() in joined_all for cand in (concept, *syns)):
                total += 16.0
                hits.append(f"概念:{concept}")

    for tok in q_tokens:
        matched_tok = False
        best_w = 0.0
        for fkey, fval in fields.items():
            if tok in fval.lower():
                best_w = max(best_w, weights[fkey])
                matched_tok = True
        if matched_tok:
            total += best_w
            if len(hits) < 8 and tok not in hits:
                hits.append(tok)

    return total, list(dict.fromkeys(hits)), exact_match


def _extract_source_profile(source_image: Path | None, source_measure: str | None) -> dict[str, Any] | None:
    if source_image is not None:
        if not source_image.is_file():
            raise FileNotFoundError(f"Source image not found: {source_image}")
        fp = compute_lab_fingerprint(source_image)
        t = fp["tone"]
        cs = fp["color_summary"]
        prominent_hues = {k for k, v in fp["hues_8"].items() if v["share"] >= 0.08}
        return {
            "luma_mean": t["luma_mean"],
            "dynamic_spread": t["dynamic_spread"],
            "sat_mean": cs["sat_mean"],
            "prominent_hues": prominent_hues,
            "warm_bias": fp["zones"]["midtones"]["b_med"],
        }

    if source_measure:
        p = Path(source_measure)
        raw_txt = p.read_text(encoding="utf-8") if p.is_file() else source_measure
        data = json.loads(raw_txt)
        # Defensively inspect arbitrary trlr_image_measure nesting
        flat = json.dumps(data, ensure_ascii=False)
        luma_mean = 50.0
        for candidate_path in [
            ("luminance", "mean"),
            ("relative_luminance", "mean"),
            ("luma", "mean"),
            ("summary", "luminance_mean"),
            ("luminance_mean",),
        ]:
            cur: Any = data
            for k in candidate_path:
                if isinstance(cur, dict) and k in cur:
                    cur = cur[k]
                else:
                    cur = None
                    break
            if isinstance(cur, (int, float)):
                luma_mean = float(cur) * 100.0 if cur <= 1.0 else float(cur)
                break

        sat_mean = 0.30
        for candidate_path in [
            ("saturation", "mean"),
            ("hsv", "saturation_mean"),
            ("saturation_mean",),
        ]:
            cur = data
            for k in candidate_path:
                if isinstance(cur, dict) and k in cur:
                    cur = cur[k]
                else:
                    cur = None
                    break
            if isinstance(cur, (int, float)):
                sat_mean = float(cur) / 100.0 if cur > 1.0 else float(cur)
                break

        spread = 50.0
        lum_obj = data.get("relative_luminance") or data.get("luminance") or {}
        if isinstance(lum_obj, dict) and isinstance(lum_obj.get("p90"), (int, float)) and isinstance(lum_obj.get("p10"), (int, float)):
            p90, p10 = float(lum_obj["p90"]), float(lum_obj["p10"])
            spread = (p90 - p10) * (100.0 if p90 <= 1.0 else 1.0)

        prominent: set[str] = set()
        for hname in ("red", "orange", "yellow", "green", "aqua", "blue", "purple", "magenta"):
            if re.search(rf'"{hname}"\s*:\s*0\.[1-9]', flat, re.I):
                prominent.add(hname)
        return {
            "luma_mean": luma_mean,
            "dynamic_spread": spread,
            "sat_mean": sat_mean,
            "prominent_hues": prominent,
            "warm_bias": 0.0,
        }
    return None


def compatibility_score(rec: dict[str, Any], src: dict[str, Any] | None, query: str) -> tuple[float, str]:
    fp = rec.get("lab_fingerprint")
    qlow = (query or "").lower()
    wants_mono = any(t in qlow for t in MONO_QUERY_TERMS)

    if not isinstance(fp, dict) or "tone" not in fp or "color_summary" not in fp:
        ca = rec.get("colorist_analysis", {})
        mood_txt = " ".join(ca.get("mood_tags", []) + ca.get("keywords_bi", [])).lower()
        is_mono_text = any(t in mood_txt for t in ("黑白", "monochrome", "achrom"))
        if is_mono_text and not wants_mono:
            return -18.0, "黑白样式非明确指定降权（公开索引模式）"
        return 0.0, "公开索引模式（同步本地样张后启用 CIELAB 相容性匹配）"

    cs = fp.get("color_summary", {})
    tone = fp.get("tone", {})
    wants_dark = any(t in qlow for t in DARK_QUERY_TERMS)
    wants_high = any(t in qlow for t in HIGH_KEY_QUERY_TERMS)

    score = 0.0
    notes: list[str] = []

    if cs.get("is_monochrome") and not wants_mono:
        score -= 18.0
        notes.append("黑白样式非明确指定降权")

    if src is None:
        return score, "；".join(notes) if notes else "纯语义检索"

    ref_luma = float(tone.get("luma_mean", 50.0))
    luma_diff = abs(ref_luma - src["luma_mean"])
    if ref_luma < 26.0 and src["luma_mean"] > 58.0 and not wants_dark:
        score -= 8.0
        notes.append("暗调样张与高调原片差异大")
    elif ref_luma > 68.0 and src["luma_mean"] < 32.0 and not wants_high:
        score -= 6.0
        notes.append("高调样张与暗调原片差异大")
    else:
        luma_bonus = max(0.0, 8.0 - luma_diff * 0.16)
        score += luma_bonus
        if luma_bonus >= 5.0:
            notes.append("明暗基调相容")

    ref_spread = float(tone.get("dynamic_spread", 50.0))
    spread_bonus = max(0.0, 4.0 - abs(ref_spread - src["dynamic_spread"]) * 0.08)
    score += spread_bonus

    hues_8 = fp.get("hues_8", {})
    if src["prominent_hues"]:
        overlap = sum(float(hues_8.get(h, {}).get("share", 0.0)) for h in src["prominent_hues"])
        hue_bonus = min(8.0, overlap * 14.0)
        score += hue_bonus
        if hue_bonus >= 3.5:
            notes.append("主色相契合")

    return score, "，".join(notes) if notes else "常规相容"


def _draw_box(draw: ImageDraw.ImageDraw, xy: list[int], radius: int = 8, fill: str | None = None, outline: str | None = None, width: int = 1) -> None:
    if hasattr(draw, "rounded_rectangle"):
        draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)
    else:
        draw.rectangle(xy, fill=fill, outline=outline, width=width)


def _contain_image(im: Image.Image, box_size: tuple[int, int]) -> Image.Image:
    out = im.convert("RGB")
    out.thumbnail(box_size, RESAMPLE_LANCZOS)
    return out


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int, max_lines: int = 2) -> list[str]:
    lines: list[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        if draw.textlength(cand, font=font) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = ch
            if len(lines) == max_lines:
                break
    if len(lines) < max_lines and cur:
        lines.append(cur)
    if len(lines) == max_lines and len("".join(lines)) < len(text):
        last = lines[-1]
        while len(last) > 1 and draw.textlength(last + "…", font=font) > max_w:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines


def _truncate(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> str:
    if draw.textlength(text, font=font) <= max_w:
        return text
    while len(text) > 1 and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text + "…"


def render_contact_sheet(results: list[dict[str, Any]], query: str, out_path: Path) -> Path:
    n = len(results)
    cols = 3 if n >= 5 else (2 if n >= 2 else 1)
    rows = max(1, math.ceil(n / cols))
    tile_w, tile_h = 468, 456
    margin = 16
    banner_h = 54

    width = cols * tile_w + (cols + 1) * margin
    height = banner_h + rows * tile_h + (rows + 1) * margin

    canvas = Image.new("RGB", (width, height), "#1E1E22")
    draw = ImageDraw.Draw(canvas)

    f_banner = load_font(22, bold=True)
    f_banner_sub = load_font(13, bold=False)
    f_badge = load_font(16, bold=True)
    f_title = load_font(15, bold=True)
    f_sub = load_font(13, bold=False)
    f_small = load_font(12, bold=False)

    q_label = query.strip() if query.strip() else "原片智能推荐"
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    draw.text((margin, 14), f"仿色候选 Contact Sheet  |  检索：{q_label}", fill="#FAFAFA", font=f_banner)
    right_note = f"共 {n} 个候选 · 请回复编号选定后开始调色  ({ts})"
    rw = draw.textlength(right_note, font=f_banner_sub)
    draw.text((max(margin, width - margin - rw), 20), right_note, fill="#A1A1AA", font=f_banner_sub)

    lib_colors = {"nikon": ("Nikon", "#2563EB"), "panasonic": ("LUMIX", "#D97706"), "custom": ("Custom", "#059669")}
    contrast_zh = {"low": "低反差", "medium": "中反差", "high": "高反差"}

    for idx, item in enumerate(results):
        r, c = divmod(idx, cols)
        x0 = margin + c * (tile_w + margin)
        y0 = banner_h + margin + r * (tile_h + margin)
        _draw_box(draw, [x0, y0, x0 + tile_w, y0 + tile_h], radius=10, fill="#27272D", outline="#3F3F46", width=1)

        # Header row: [1] Name + Library pill
        num_str = f"[{idx + 1}]"
        draw.text((x0 + 12, y0 + 10), num_str, fill="#38BDF8", font=f_badge)

        lib_txt, lib_bg = lib_colors.get(item["library"], ("Ref", "#52525B"))
        pill_w = int(draw.textlength(lib_txt, font=f_small)) + 16
        pill_x = x0 + tile_w - 12 - pill_w
        _draw_box(draw, [pill_x, y0 + 10, pill_x + pill_w, y0 + 30], radius=5, fill=lib_bg)
        draw.text((pill_x + 8, y0 + 12), lib_txt, fill="#FFFFFF", font=f_small)

        title_x = x0 + 12 + int(draw.textlength(num_str + " ", font=f_badge))
        title_max_w = max(80, pill_x - title_x - 8)
        draw.text((title_x, y0 + 11), _truncate(draw, item["name"], f_title, title_max_w), fill="#FFFFFF", font=f_title)

        # Subtitle: creator + video thumbnail warning
        creator_line = f"{item['creator']}  ·  score {item['score']:.1f}"
        if item.get("sample_kind") == "official_example_video_thumbnail":
            creator_line += "  ·  [视频缩略图]"
        draw.text((x0 + 12, y0 + 35), _truncate(draw, creator_line, f_sub, tile_w - 24), fill="#A1A1AA", font=f_sub)

        # Image box
        img_box_w, img_box_h = tile_w - 24, 268
        img_x, img_y = x0 + 12, y0 + 58
        draw.rectangle([img_x, img_y, img_x + img_box_w, img_y + img_box_h], fill="#141418")
        with Image.open(ROOT / item["sample_path"]) as sim:
            contained = _contain_image(sim, (img_box_w, img_box_h))
        px = img_x + (img_box_w - contained.width) // 2
        py = img_y + (img_box_h - contained.height) // 2
        canvas.paste(contained, (px, py))

        # 3-zone Lab color swatches + tone tag
        fp = item["lab_fingerprint"]
        zones = fp["zones"]
        t = fp["tone"]
        sw_y = img_y + img_box_h + 10
        sw_step = 98
        for zi, (zk, zlbl) in enumerate([("shadows", "暗部"), ("midtones", "中间"), ("highlights", "高光")]):
            sx = x0 + 12 + zi * sw_step
            zd = zones[zk]
            _draw_box(draw, [sx, sw_y, sx + 22, sw_y + 20], radius=4, fill=zd["swatch_hex"], outline="#52525B")
            draw.text((sx + 27, sw_y + 2), f"{zlbl}:{zd['cast_zh']}", fill="#E4E4E7", font=f_small)

        tone_tag = contrast_zh.get(t["contrast_class"], "中反差")
        if t["black_lift"] >= 7.5:
            tone_tag += "·抬黑"
        if fp["color_summary"]["is_monochrome"]:
            tone_tag = "黑白"
        tag_x = x0 + 12 + 3 * sw_step + 4
        draw.text((tag_x, sw_y + 2), _truncate(draw, tone_tag, f_small, x0 + tile_w - 12 - tag_x), fill="#93C5FD", font=f_small)

        # 2-line Chinese summary + mood tags
        ca = item["colorist_analysis"]
        summary_lines = _wrap_lines(draw, ca["summary_zh"], f_sub, tile_w - 24, max_lines=2)
        for li, line in enumerate(summary_lines):
            draw.text((x0 + 12, sw_y + 28 + li * 19), line, fill="#D4D4D8", font=f_sub)

        mood_txt = "标签：" + " / ".join(ca.get("mood_tags", [])[:4]) + "  ·  " + ca.get("curve_style", "")
        draw.text((x0 + 12, sw_y + 70), _truncate(draw, mood_txt, f_small, tile_w - 24), fill="#9CA3AF", font=f_small)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=92)
    return out_path.resolve()


def search_looks(
    query: str,
    library: str = "all",
    limit: int = 6,
    source_image: Path | None = None,
    source_measure: str | None = None,
    index_override: Path | None = None,
) -> tuple[list[dict[str, Any]], str]:
    records, source_mode = load_records(library, index_override=index_override)
    if not records:
        return [], source_mode

    src_profile = _extract_source_profile(source_image, source_measure)
    q_tokens = tokenize(query)

    scored: list[dict[str, Any]] = []
    any_exact = False
    for rec in records:
        t_score, hits, is_exact = text_score(rec, query, q_tokens)
        if is_exact:
            any_exact = True
        if query.strip() and t_score <= 0.0:
            continue
        c_score, c_note = compatibility_score(rec, src_profile, query)
        ev_mult = 0.85 + 0.15 * float(rec.get("evidence_weight", 1.0))
        raw_total = (t_score + c_score) if query.strip() else (20.0 + c_score)
        final_score = max(0.0, raw_total) * ev_mult
        item = dict(rec)
        item["score"] = round(final_score, 2)
        item["matched_hits"] = hits
        item["compatibility_note"] = c_note
        item["sample_abs_path"] = str((ROOT / rec["sample_path"]).resolve())
        item["sample_available"] = (ROOT / rec["sample_path"]).is_file()
        scored.append(item)

    scored.sort(key=lambda x: (-x["score"], -x.get("evidence_weight", 1.0), x["name"].casefold()))

    k = max(1, limit)
    top = scored[:k]

    # Ensure cross-library diversity when searching all libraries with >=4 slots and no exact single-name query
    if library == "all" and k >= 4 and len(top) == k and not any_exact:
        libs_in_top = {x["library"] for x in top}
        if len(libs_in_top) == 1 and top[0]["score"] > 0:
            primary_lib = top[0]["library"]
            other_lib = "panasonic" if primary_lib == "nikon" else "nikon"
            alt = next((x for x in scored[k:] if x["library"] == other_lib and x["score"] >= 0.45 * top[0]["score"]), None)
            if alt is not None:
                top[-1] = alt

    return top, source_mode


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("query", nargs="?", default="", help="中文/英文风格、场景、摄影师或配方名（可留空做原片智能推荐）")
    p.add_argument("--library", choices=["all", "nikon", "panasonic", "custom"], default="all")
    p.add_argument("--limit", type=int, default=6)
    p.add_argument("--source-image", type=Path, default=None, help="Optional source preview image path for Lab compatibility")
    p.add_argument("--source-measure", default=None, help="Optional JSON string or path from trlr_image_measure")
    p.add_argument("--index", type=Path, default=None, help="Optional explicit index JSON path")
    p.add_argument("--contact-sheet", type=Path, default=DEFAULT_SHEET, help="Output Contact Sheet JPEG path")
    p.add_argument("--no-contact-sheet", action="store_true", help="Skip rendering Contact Sheet image")
    p.add_argument("--json", action="store_true", help="Emit JSON output")
    args = p.parse_args()

    results, index_mode = search_looks(
        query=args.query,
        library=args.library,
        limit=args.limit,
        source_image=args.source_image,
        source_measure=args.source_measure,
        index_override=args.index,
    )

    sheet_path: str | None = None
    missing_samples = [r for r in results if not r.get("sample_available")]
    if results and not args.no_contact_sheet and not missing_samples:
        sheet_out = args.contact_sheet if args.contact_sheet.is_absolute() else (ROOT / args.contact_sheet)
        sheet_path = str(render_contact_sheet(results, args.query, sheet_out))

    if args.json:
        payload = {
            "query": args.query,
            "library": args.library,
            "index_mode": index_mode,
            "count": len(results),
            "contact_sheet_path": sheet_path,
            "contact_sheet_note": (
                None if sheet_path or args.no_contact_sheet
                else "本地官方样张未同步，已跳过 Contact Sheet 生成；请运行 sync_nikon_recipe_catalog.py / sync_panasonic_lut_catalog.py + build_lab_fingerprints.py + merge_unified_index.py"
            ),
            "results": [
                {
                    "rank": i,
                    "id": r["id"],
                    "library": r["library"],
                    "library_label": r["library_label"],
                    "name": r["name"],
                    "creator": r["creator"],
                    "score": r["score"],
                    "matched_hits": r["matched_hits"],
                    "compatibility_note": r["compatibility_note"],
                    "sample_kind": r["sample_kind"],
                    "evidence_weight": r["evidence_weight"],
                    "sample_available": r["sample_available"],
                    "sample_path": r["sample_abs_path"] if r["sample_available"] else None,
                    "source_page": r["source_page"],
                    "base_profile": r.get("base_profile"),
                    "lab_fingerprint": r.get("lab_fingerprint"),
                    "colorist_analysis": r["colorist_analysis"],
                }
                for i, r in enumerate(results, 1)
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    print(f"检索：{args.query or '(原片智能推荐)'} | 库：{args.library} | 索引模式：{index_mode} | 返回 {len(results)} 条")
    if sheet_path:
        print(f"Contact Sheet：{sheet_path}")
    elif results and missing_samples and not args.no_contact_sheet:
        print("提示：当前处于公开索引模式（本地官方样张未同步），未生成 Contact Sheet。如需本地看图与 CIELAB 检索，请按 README 运行 sync_*、build_lab_fingerprints.py 与 merge_unified_index.py。")
    for i, r in enumerate(results, 1):
        ca = r["colorist_analysis"]
        sample_disp = r["sample_abs_path"] if r["sample_available"] else "未同步本地样张"
        print(
            f"\n[{i}] {r['name']} — {r['creator']} ({r['library_label']}, score={r['score']}, {r['sample_kind']})\n"
            f"    定性：{ca['summary_zh']}\n"
            f"    相容：{r['compatibility_note']} | 曲线：{ca['curve_style']}\n"
            f"    样张：{sample_disp}\n"
            f"    来源：{r['source_page']}"
        )


if __name__ == "__main__":
    main()
