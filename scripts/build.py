#!/usr/bin/env python3
"""
AI FlipYear Builder v3.0 (Zero external dependencies, Lightweight-Model Bulletproof).

Design principle:
  Deterministic mechanics (calendar grids, daily counts, hourly/weekday distributions,
  default stationery palettes, default stickers, Harness/Model rosters, icons, and
  pre-generated Lyria 4 BGM audio) are hydrated automatically by this script so even
  lightweight non-multimodal models (e.g. DeepSeek V4.1 Flash) only need to author
  concise, privacy-redacted narrative JSON and still produce studio-grade flipbooks.

Injects into templates/<template>.html:
  - /*__AI_FLIPYEAR_DATA__*/  -> window.__AI_FLIPYEAR_DATA__
  - /*__AI_FLIPYEAR_ICONS__*/ -> window.__AI_FLIPYEAR_ICONS__
  - /*__AI_FLIPYEAR_AUDIO__*/ -> window.__AI_FLIPYEAR_AUDIO__
"""

from __future__ import annotations

import argparse
import base64
import calendar
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan import derive_model_migration  # noqa: E402  (one migration rule for scan + build)


DATA_PLACEHOLDER = "/*__AI_FLIPYEAR_DATA__*/"
ICONS_PLACEHOLDER = "/*__AI_FLIPYEAR_ICONS__*/"
AUDIO_PLACEHOLDER = "/*__AI_FLIPYEAR_AUDIO__*/"

MONTH_META = [
    ("January", "一月", "#6B8BA4", ["coffee", "spark"]),
    ("February", "二月", "#C98A7C", ["cat", "book"]),
    ("March", "三月", "#6E9B7F", ["terminal", "rocket", "gear"]),
    ("April", "四月", "#D19A5A", ["film", "bug", "spark"]),
    ("May", "五月", "#5B8A8A", ["book", "gear", "coffee"]),
    ("June", "六月", "#7D88A8", ["palette", "spark"]),
    ("July", "七月", "#C9735B", ["lightning", "dog", "rocket"]),
    ("August", "八月", "#B88B4A", ["chip", "gear", "terminal"]),
    ("September", "九月", "#8E7F9B", ["moon", "coffee", "book"]),
    ("October", "十月", "#C46D4E", ["lightning", "moon", "coffee"]),
    ("November", "十一月", "#5D7A6E", ["crown", "gamepad", "chip"]),
    ("December", "十二月", "#9E5A5A", ["rocket", "chip", "spark"]),
]

VALID_STICKERS = {
    "coffee", "moon", "rocket", "bug", "terminal", "spark", "chip", "gamepad",
    "dog", "book", "gear", "crown", "cat", "lightning", "palette", "film",
}
VALID_ICONS = VALID_STICKERS | {"flame", "sparkle", "trophy"}

# Hard privacy leak patterns (block build unless --allow-leaks is explicitly passed)
HARD_LEAK_RULES = [
    ("API/Token 密钥前缀", re.compile(r"(?:\bsk-[A-Za-z0-9_-]{12,}|\bAQ\.[A-Za-z0-9_-]{20,}|\bAIza[0-9A-Za-z_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{20,}|\bxox[baprs]-[A-Za-z0-9-]{10,}|\bAKIA[0-9A-Z]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----)")),
    ("明文 URL", re.compile(r"https?://\S+", re.IGNORECASE)),
    ("邮箱地址", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("本机绝对路径", re.compile(r"(?:(?<![A-Za-z0-9])/(?:Users|home|var|etc|opt|tmp)/[^\s\"'，。；：、]+|[A-Za-z]:\\[^\s\"'，。；：、]+|~/\.?[A-Za-z0-9_.-]+/[^\s\"'，。；：、]+)")),
    ("原始 MCP 工具名", re.compile(r"\bmcp__[A-Za-z0-9_-]+")),
]

# Soft privacy / formatting warnings
TICKET_ALLOWLIST = {
    "GPT", "CLI", "MCP", "API", "SDK", "HTTP", "HTTPS", "UTF", "ISO", "JSON", "HTML",
    "CSS", "PNG", "JPG", "MP4", "WEBM", "BGM", "LLM", "SQL", "SSH", "DNS", "TLS", "SSL",
    "VPN", "VPC", "GCP", "AWS", "IOS", "MAC", "CPU", "GPU", "RAM", "FPS", "BPM", "DPI",
    "RGB", "SVG", "PDF", "GIF", "URL", "USB", "WIFI", "ESP", "NO", "AI", "UI", "UX", "PR",
    "OS", "GLM", "QWEN", "DEEPSEEK", "V4", "V3", "V2", "V1", "K3", "O3", "O4",
}
RE_TICKET = re.compile(r"\b([A-Z]{2,6})-(\d{2,6})\b")
RE_ZH_EXACT_TIME = re.compile(r"(?:零|一|二|两|三|四|五|六|七|八|九|十|十一|十二)点(?:[一二三四五六七八九十零]{2,}|[一二三四五六七八九]分)")
RE_ZH_EXACT_PCT = re.compile(r"(?:百分之[一二三四五六七八九十零]+|[一二三四五六七八九]成[一二三四五六七八九])")

# Visual width limits matching schema.md (CJK/fullwidth = 1.0, ASCII = 0.5)
LENGTH_LIMITS = [
    ("cover.tagline", 36),
    ("overview.token_breakdown.equiv.text", 28),
    ("overview.token_breakdown.equiv.note", 28),
    ("overview.latest_night.story", 28),
    ("overview.busiest_day.story", 28),
    ("overview.harnesses_journey[].role_tag", 8),
    ("overview.harnesses_journey[].quip", 20),
    ("overview.models_journey[].quip", 20),
    ("overview.top_catchphrases[].quip", 20),
    ("overview.model_migration.persona", 8),
    ("overview.model_migration.verdict", 24),
    ("insights.archetype.summary", 70),
    ("insights.fun_facts[].title", 8),
    ("insights.fun_facts[].value", 12),
    ("insights.fun_facts[].detail", 32),
    ("insights.tool_awards[].award", 8),
    ("insights.tool_awards[].reason", 22),
    ("insights.model_awards[].award", 8),
    ("insights.model_awards[].reason", 16),
    ("insights.evolution_quote", 56),
    ("insights.evolution.before.title", 10),
    ("insights.evolution.before.quote", 18),
    ("insights.evolution.before.points[]", 20),
    ("insights.evolution.after.title", 10),
    ("insights.evolution.after.quote", 18),
    ("insights.evolution.after.points[]", 20),
    ("insights.creations[].title", 8),
    ("insights.creations[].detail", 20),
    ("insights.conversions[].value", 10),
    ("insights.conversions[].equals", 18),
    ("insights.conversions[].note", 14),
    ("insights.top_skills[].tag", 14),
    ("insights.voice.title", 16),
    ("insights.voice.summary", 64),
    ("insights.voice.codes[].meaning", 6),
    ("insights.voice.codes[].quip", 18),
    ("months[].theme_title", 10),
    ("months[].mood_tag", 6),
    ("months[].top_three[].title", 16),
    ("months[].top_three[].detail", 30),
    ("months[].notes[].label", 8),
    ("months[].notes[].value", 10),
    ("months[].notes[].detail", 16),
    ("months[].highlight_card.headline", 16),
    ("months[].highlight_card.body", 68),
]


def cjk_len(text: str) -> float:
    return sum(0.5 if ord(ch) < 128 else 1.0 for ch in text)


def _iter_strings(obj: Any, path: str = ""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            sub = f"{path}.{k}" if path else k
            yield from _iter_strings(v, sub)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _iter_strings(v, f"{path}[{i}]")


def _walk_pattern(obj: Any, parts: List[str], prefix: str = ""):
    if not parts:
        if isinstance(obj, str):
            yield prefix, obj
        return
    head, tail = parts[0], parts[1:]
    if head.endswith("[]"):
        key = head[:-2]
        items = obj.get(key) if isinstance(obj, dict) else None
        if isinstance(items, list):
            for i, item in enumerate(items):
                sub = f"{prefix}.{key}[{i}]" if prefix else f"{key}[{i}]"
                yield from _walk_pattern(item, tail, sub)
    elif isinstance(obj, dict) and head in obj:
        sub = f"{prefix}.{head}" if prefix else head
        yield from _walk_pattern(obj[head], tail, sub)


def lint_year_book(raw_data: Dict[str, Any], icons: Dict[str, Any]) -> tuple[List[str], List[str]]:
    """Run deterministic privacy, layout-length, and asset-ID checks on authored year-book.json."""
    errors: List[str] = []
    warnings: List[str] = []

    # 1. Privacy & formatting scans across all authored strings
    for path, val in _iter_strings(raw_data):
        if not val.strip():
            continue
        for label, pat in HARD_LEAK_RULES:
            m = pat.search(val)
            if m:
                snippet = m.group(0)[:48]
                errors.append(f"{path}: 命中{label} ({snippet})")
        for m in RE_TICKET.finditer(val):
            if m.group(1) not in TICKET_ALLOWLIST:
                warnings.append(f"{path}: 疑似内部工单/代号 ({m.group(0)})")
        if RE_ZH_EXACT_TIME.search(val):
            warnings.append(f"{path}: 中文精确时刻无法被隐私模式模糊，请改用阿拉伯数字（如 02:51）")
        if RE_ZH_EXACT_PCT.search(val):
            warnings.append(f"{path}: 中文精确比例无法被隐私模式模糊，请改用阿拉伯数字（如 63%）或粗粒度词")

    # 2. Visual length checks (allow +1.5 grace for punctuation)
    for pattern, limit in LENGTH_LIMITS:
        for path, val in _walk_pattern(raw_data, pattern.split(".")):
            w = cjk_len(val)
            if w > limit + 1.5:
                warnings.append(f"{path}: 视觉字数 {w:g} 超过建议上限 {limit}（「{val[:24]}…」）")

    # 3. Valid asset IDs & list bounds
    known_h = set((icons.get("harnesses") or {}).keys())
    known_m = set((icons.get("models") or {}).keys())
    ov = raw_data.get("overview") or {}
    for i, h in enumerate(ov.get("harnesses_journey") or ov.get("tools_journey") or []):
        if isinstance(h, dict) and h.get("id") and known_h and h["id"] not in known_h:
            warnings.append(f"overview.harnesses_journey[{i}].id: 未知工作台 ID '{h['id']}'（将退化为首字母徽章）")
    for i, mod in enumerate(ov.get("models_journey") or []):
        if isinstance(mod, dict) and mod.get("vendor") and known_m and mod["vendor"] not in known_m:
            warnings.append(f"overview.models_journey[{i}].vendor: 未知厂商 ID '{mod['vendor']}'")
    ins = raw_data.get("insights") or {}
    for list_k, cap in (("top_skills", 8), ("creations", 9), ("conversions", 6), ("tool_awards", 6), ("model_awards", 3)):
        arr = ins.get(list_k)
        if isinstance(arr, list) and len(arr) > cap:
            warnings.append(f"insights.{list_k}: 共 {len(arr)} 条，版面仅展示前 {cap} 条")
    vc = (ins.get("voice") or {}).get("codes")
    if isinstance(vc, list) and len(vc) > 6:
        warnings.append(f"insights.voice.codes: 共 {len(vc)} 条，版面仅展示前 6 条")
    for field in ("fun_facts", "creations", "conversions"):
        for i, item in enumerate(ins.get(field) or []):
            if isinstance(item, dict) and item.get("icon") and item["icon"] not in VALID_ICONS:
                warnings.append(f"insights.{field}[{i}].icon: 未知图标 ID '{item['icon']}'")
    for i, item in enumerate(vc or []):
        if isinstance(item, dict) and item.get("icon") and item["icon"] not in VALID_ICONS:
            warnings.append(f"insights.voice.codes[{i}].icon: 未知图标 ID '{item['icon']}'")
    for m in raw_data.get("months") or []:
        if not isinstance(m, dict):
            continue
        mn = m.get("month", "?")
        for st in m.get("stickers") or []:
            if st not in VALID_STICKERS:
                warnings.append(f"months[{mn}].stickers: 未知贴纸 ID '{st}'")
        for i, note in enumerate(m.get("notes") or []):
            if isinstance(note, dict) and note.get("icon") and note["icon"] not in VALID_ICONS:
                warnings.append(f"months[{mn}].notes[{i}].icon: 未知图标 ID '{note['icon']}'")

    return errors, warnings


def load_icons_manifest(skill_root: Path) -> Dict[str, Any]:
    manifest_path = skill_root / "assets" / "icons" / "manifest.json"
    if manifest_path.exists():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    return {"harnesses": {}, "models": {}}


def load_audio_manifest(skill_root: Path) -> Dict[str, Any]:
    """Load pre-generated Lyria 4 BGM tracks and inline as base64 data URIs for offline playback."""
    audio_dir = skill_root / "assets" / "audio"
    manifest_path = audio_dir / "manifest.json"
    if not manifest_path.exists():
        return {"tracks": []}
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    tracks_out = []
    for t in raw.get("tracks", []):
        fn = t.get("file")
        if not fn:
            continue
        fp = audio_dir / fn
        if not fp.exists():
            continue
        mime = t.get("mime") or ("audio/mpeg" if fp.suffix.lower() == ".mp3" else "audio/ogg")
        b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
        tracks_out.append(
            {
                "id": t.get("id", fp.stem),
                "title": t.get("title", fp.stem),
                "subtitle": t.get("subtitle", ""),
                "mood": t.get("mood", ""),
                "bpm": t.get("bpm", 80),
                "duration_s": t.get("duration_s", 36),
                "source": t.get("source", "Lyria 4"),
                "mime": mime,
                "data_uri": f"data:{mime};base64,{b64}",
            }
        )
    return {"tracks": tracks_out}


def hydrate_and_normalize(data: Dict[str, Any], digest: Optional[Dict[str, Any]], icons: Dict[str, Any]) -> Dict[str, Any]:
    """
    Merge deterministic stats from scan-digest.json (if supplied) and fill any
    missing structural defaults so lightweight models never break layout or calendars.
    """
    d_ov = (digest or {}).get("overview", {}) if isinstance(digest, dict) else {}
    d_months_list = (digest or {}).get("months", []) if isinstance(digest, dict) else []
    d_months = {m.get("month"): m for m in d_months_list if isinstance(m, dict) and m.get("month")}

    year = int(data.get("year") or (digest or {}).get("year") or 2026)
    data["year"] = year
    data.setdefault("schema_version", "3.0")

    # Author defaults
    author = data.setdefault("author", {})
    author.setdefault("display_name", f"{year} 的我")
    author.setdefault("handle", "")
    author.setdefault("privacy_label", "")

    # Overview hydration
    ov = data.setdefault("overview", {})
    for k in (
        "total_sessions", "total_user_messages", "total_assistant_messages", "total_active_days",
        "longest_streak_days", "peak_hour", "weekend_share_pct",
        "hourly_distribution", "weekday_distribution", "total_tokens",
    ):
        if ov.get(k) is None and d_ov.get(k) is not None:
            ov[k] = d_ov[k]
    # Merge token_breakdown key-by-key so authored overrides (e.g. equiv) never wipe scanned token stats
    if isinstance(d_ov.get("token_breakdown"), dict):
        tb = dict(ov.get("token_breakdown") or {}) if isinstance(ov.get("token_breakdown"), dict) else {}
        for tk, tv in d_ov["token_breakdown"].items():
            if tb.get(tk) is None and tv is not None:
                tb[tk] = tv
        ov["token_breakdown"] = tb
    if not ov.get("longest_streak_range") and isinstance(d_ov.get("longest_streak_range"), list) and len(d_ov["longest_streak_range"]) == 2:
        a, b = d_ov["longest_streak_range"]
        ov["longest_streak_range"] = f"{a[5:].replace('-', '.')} – {b[5:].replace('-', '.')}"
    if ov.get("late_night_messages") is None:
        ln = d_ov.get("latest_night") or {}
        if ln.get("total_late_night_messages") is not None:
            ov["late_night_messages"] = ln["total_late_night_messages"]
    if not ov.get("action_stats") and d_ov.get("action_stats"):
        ov["action_stats"] = d_ov["action_stats"]
    if isinstance(d_ov.get("prompt_style"), dict):
        ps = dict(ov.get("prompt_style") or {}) if isinstance(ov.get("prompt_style"), dict) else {}
        for pk, pv in d_ov["prompt_style"].items():
            if ps.get(pk) is None and pv is not None:
                ps[pk] = pv
        ov["prompt_style"] = ps

    # Only time/date/count are copied from the digest; its raw topics stay out of the book.
    def zh_date(iso: str) -> str:
        try:
            return f"{int(iso[5:7])} 月 {int(iso[8:10])} 日"
        except (ValueError, TypeError):
            return ""
    d_ln = d_ov.get("latest_night") or {}
    ln = ov["latest_night"] = dict(ov.get("latest_night") or {})
    if not ln.get("time") and isinstance(d_ln.get("datetime"), str) and len(d_ln["datetime"]) >= 16:
        ln["time"] = d_ln["datetime"][11:16]
        ln.setdefault("date", zh_date(d_ln["datetime"]))
    d_bd = d_ov.get("busiest_day") or {}
    bd = ov["busiest_day"] = dict(ov.get("busiest_day") or {})
    if not bd.get("messages") and d_bd.get("user_messages"):
        bd["messages"] = int(d_bd["user_messages"])
        bd.setdefault("date", zh_date(str(d_bd.get("date") or "")))
    # High-frequency words: 1–4 CJK characters keeps out paths, URLs and English codenames.
    # Two-character names can still pass, so the model reviews this list during redaction.
    cps = [c for c in (ov.get("top_catchphrases") or []) if isinstance(c, (dict, str))]
    if len(cps) < 6 and d_ov.get("top_catchphrases"):
        have = {c if isinstance(c, str) else c.get("phrase") for c in cps}
        cps += [
            {"phrase": c["phrase"], "count": int(c.get("count") or 0)}
            for c in d_ov["top_catchphrases"]
            if isinstance(c, dict) and isinstance(c.get("phrase"), str) and c["phrase"] not in have
            and re.fullmatch(r"[\u4e00-\u9fff]{1,4}", c["phrase"])
        ]
        ov["top_catchphrases"] = cps[:12]
    # top_skills and voice are never auto-filled: skill names and directives need human-grade redaction.

    # Hydrate harnesses_journey if missing
    harness_colors = {k: v.get("color", "#6E7B78") for k, v in (icons.get("harnesses") or {}).items()}
    hb_by_id = {h.get("id"): h for h in (d_ov.get("harnesses_breakdown") or []) if isinstance(h, dict)}
    # Authored entries (story fields only) get their numbers merged in by id; authored values win.
    for h in ov.get("harnesses_journey") or ov.get("tools_journey") or []:
        src = hb_by_id.get(h.get("id")) if isinstance(h, dict) else None
        if not src:
            continue
        for k, sk in (("sessions", "sessions"), ("messages", "user_messages"), ("active_days", "active_days"), ("active_months", "active_months")):
            if h.get(k) in (None, [], 0) and src.get(sk) is not None:
                h[k] = src[sk]
        h.setdefault("name", src.get("label", h["id"]))
        h.setdefault("color", harness_colors.get(h["id"], "#6E7B78"))
    # Harnesses come from scan.py's fixed list of public tools, so ones the model skipped are appended.
    authored = ov.get("harnesses_journey") or ov.get("tools_journey")
    if authored:
        have = {h.get("id") for h in authored if isinstance(h, dict)}
        for h in d_ov.get("harnesses_breakdown") or []:
            if h.get("id") and h["id"] not in have and (h.get("user_messages") or h.get("sessions")):
                authored.append({
                    "id": h["id"], "name": h.get("label", h["id"]), "sessions": h.get("sessions", 0),
                    "messages": h.get("user_messages", 0), "active_days": h.get("active_days", 0),
                    "active_months": h.get("active_months", []), "role_tag": f"{len(h.get('active_months', []))} 个月陪伴",
                    "color": harness_colors.get(h["id"], "#6E7B78"),
                })
    # Tier is left to the template, which buckets by message share (main / phase / special / cameo).
    if not ov.get("harnesses_journey") and not ov.get("tools_journey") and d_ov.get("harnesses_breakdown"):
        hj = []
        for h in d_ov["harnesses_breakdown"]:
            hj.append(
                {
                    "id": h["id"],
                    "name": h.get("label", h["id"]),
                    "sessions": h.get("sessions", 0),
                    "messages": h.get("user_messages", 0),
                    "active_days": h.get("active_days", 0),
                    "active_months": h.get("active_months", []),
                    "role_tag": f"{len(h.get('active_months', []))} 个月陪伴",
                    "color": harness_colors.get(h["id"], "#6E7B78"),
                }
            )
        ov["harnesses_journey"] = hj

    # Hydrate models_journey: merge numbers into authored entries by name, or build the list if missing
    mb_by_name = {m.get("name"): m for m in (d_ov.get("models_breakdown") or []) if isinstance(m, dict)}
    for m in ov.get("models_journey") or []:
        src = mb_by_name.get(m.get("name")) if isinstance(m, dict) else None
        if not src:
            continue
        for k in ("sessions", "turns", "tokens", "active_months", "harnesses"):
            if m.get(k) in (None, [], 0) and src.get(k) is not None:
                m[k] = src[k]
        m.setdefault("vendor", src.get("vendor", "other"))
    if not ov.get("models_journey") and d_ov.get("models_breakdown"):
        mj = []
        mb = d_ov["models_breakdown"][:18]
        max_score = max(1, max((m.get("sessions", 0) * 10 + m.get("turns", 0)) for m in mb))
        for m in mb:
            sc = m.get("sessions", 0) * 10 + m.get("turns", 0)
            ratio = sc / max_score
            level = 5 if ratio >= 0.45 else (4 if ratio >= 0.15 else (3 if ratio >= 0.05 else (2 if ratio >= 0.015 else 1)))
            mj.append(
                {
                    "name": m["name"],
                    "vendor": m.get("vendor", "other"),
                    "sessions": m.get("sessions", 0),
                    "turns": m.get("turns", 0),
                    "tokens": m.get("tokens", 0),
                    "level": level,
                    "active_months": m.get("active_months", []),
                    "harnesses": m.get("harnesses", []),
                }
            )
        ov["models_journey"] = mj

    # Model migration (换心月历): always re-derived from digest months so legacy digests
    # (months[].top_models only) and new ones (months[].model_mix) share one rule.
    # Authored persona / verdict win over the computed defaults.
    authored_mig = ov.get("model_migration") if isinstance(ov.get("model_migration"), dict) else {}
    d_mig = d_ov.get("model_migration") if isinstance(d_ov.get("model_migration"), dict) else {}
    if d_months_list:
        mig = derive_model_migration(
            d_months_list,
            d_ov.get("models_breakdown"),
            multi_vendor_days=d_mig.get("multi_vendor_days"),
            peak_multi_vendor_day=d_mig.get("peak_multi_vendor_day"),
        )
        if mig:
            for k in ("persona", "verdict"):
                if isinstance(authored_mig.get(k), str) and authored_mig[k].strip():
                    mig[k] = authored_mig[k].strip()
            ov["model_migration"] = mig

    # Cover defaults
    cover = data.setdefault("cover", {})
    cover.setdefault("title", f"{year} AI 搭档年鉴")
    cover.setdefault("subtitle", f"我和 AI 并肩折腾的 {ov.get('total_active_days', 0)} 天")
    cover.setdefault("stamp_text", f"{year} EDITION")
    cover.setdefault("tagline", f"全年共发出 {ov.get('total_user_messages', 0):,} 条指令")
    cover.setdefault("badge", "年度搭档")

    # Insights defaults
    ins = data.setdefault("insights", {})
    arch = ins.setdefault("archetype", {})
    arch.setdefault("name", "AI 协作总导演")
    arch.setdefault("english_tag", "AI COLLABORATOR")
    arch.setdefault("summary", "这一年，你把 AI 变成了并肩造物与思考的日常搭档。")
    arch.setdefault("traits", ["多工具协同", "持续探索"])
    ins.setdefault("fun_facts", [])
    ins.setdefault("tool_awards", [])
    ins.setdefault("top_skills", [])

    # Hydrate 12 months deterministically (even if lightweight model only authored active months!)
    raw_months = data.get("months") or []
    by_m = {int(m.get("month")): m for m in raw_months if isinstance(m, dict) and m.get("month")}
    final_months: List[Dict[str, Any]] = []
    for m_num in range(1, 13):
        en_name, zh_name, def_color, def_stickers = MONTH_META[m_num - 1]
        m = dict(by_m.get(m_num, {}))
        dm = d_months.get(m_num, {})

        m["month"] = m_num
        m.setdefault("en_name", en_name)
        m.setdefault("zh_name", zh_name)
        m.setdefault("accent_color", def_color)
        m["days_in_month"] = int(m.get("days_in_month") or dm.get("days_in_month") or calendar.monthrange(year, m_num)[1])
        m["first_weekday"] = int(m.get("first_weekday") if m.get("first_weekday") is not None else (dm.get("first_weekday") if dm.get("first_weekday") is not None else calendar.monthrange(year, m_num)[0]))

        for stat_k in ("sessions", "user_messages", "active_days", "tokens", "output_tokens", "cache_read_tokens"):
            if m.get(stat_k) is None:
                m[stat_k] = int(dm.get(stat_k) or 0)
        if not m.get("daily_counts") and dm.get("daily_counts"):
            m["daily_counts"] = dm["daily_counts"]
        m.setdefault("daily_counts", {})
        if m.get("peak_day") is None and dm.get("peak_day"):
            m["peak_day"] = dm["peak_day"]

        # Status inference
        is_quiet = (m.get("user_messages", 0) == 0 and m.get("sessions", 0) == 0)
        m.setdefault("status", "quiet" if is_quiet else "active")

        # Crew (Harness x Model) hydration from digest if omitted
        if not m.get("crew") and (dm.get("harnesses") or dm.get("top_models")):
            m["crew"] = {
                "harnesses": [
                    {"id": h["id"], "name": h.get("label", h["id"]), "messages": h.get("messages", 0), "sessions": h.get("sessions", 0)}
                    for h in (dm.get("harnesses") or [])[:3]
                ],
                "models": [
                    {"name": mod["name"], "vendor": mod.get("vendor", "other")}
                    for mod in (dm.get("top_models") or [])[:3]
                ],
            }
        if not m.get("main_tool"):
            hs = (m.get("crew") or {}).get("harnesses") or []
            m["main_tool"] = hs[0]["name"] if hs else ""

        # Validate & fallback stickers
        raw_st = [s for s in (m.get("stickers") or []) if s in VALID_STICKERS]
        m["stickers"] = raw_st[:3] if raw_st else def_stickers

        # Quiet month graceful defaults
        if m["status"] == "quiet":
            m.setdefault("theme_title", "静待留白")
            m.setdefault("mood_tag", "蓄力中")
            m.setdefault("top_three", [
                {"title": "本机暂未留下对话足迹", "detail": "把时间留给线下思考与休整"},
                {"title": "灵感在后台悄悄蓄力", "detail": "等待下一个开机的日子"},
                {"title": "留白本身也是节奏的一部分", "detail": "日历空着，好戏还在后头"},
            ])
            hc = m.setdefault("highlight_card", {})
            hc.setdefault("kicker", f"{en_name.upper()} · NO.{m_num:02d}")
            hc.setdefault("headline", "安静留白的一页")
            hc.setdefault("body", "这一页没有敲下多少指令，留给生活和蓄力。")
            hc.setdefault("stat_label", "本月状态")
            hc.setdefault("stat_value", "蓄力留白")
            hc.setdefault("stamp", "STANDBY")
        else:
            m.setdefault("theme_title", f"{zh_name}足迹")
            m.setdefault("mood_tag", "并肩前行")
            given = [t for t in (m.get("top_three") or []) if isinstance(t, dict) and t.get("title")]
            if len(given) < 3:
                pk = m.get("peak_day") or {}
                t3 = [{"title": f"完成 {m['sessions']} 次 AI 协同会话", "detail": f"累计发出 {m['user_messages']:,} 条指令"}]
                if pk.get("day"):
                    t3.append({"title": f"{m_num} 月 {pk['day']} 日火力最猛", "detail": f"单日发出 {pk.get('messages', 0)} 条指令"})
                t3.append({"title": f"活跃 {m['active_days']} 天", "detail": f"主力搭档 {m['main_tool']}" if m.get("main_tool") else "和 AI 保持日常节奏"})
                m["top_three"] = (given + t3)[:3]
            hc = m.setdefault("highlight_card", {})
            hc.setdefault("kicker", f"{en_name.upper()} · NO.{m_num:02d}")
            hc.setdefault("headline", m["theme_title"])
            hc.setdefault("body", f"本月活跃 {m['active_days']} 天，与 AI 搭档完成 {m['sessions']} 次会话。")
            hc.setdefault("stat_label", "本月活跃")
            hc.setdefault("stat_value", f"{m['active_days']} 天")
            hc.setdefault("stamp", en_name.upper())

        final_months.append(m)

    data["months"] = final_months
    return data


def main():
    parser = argparse.ArgumentParser(
        description="Build standalone AI FlipYear HTML from year-book.json with built-in privacy & layout lint."
    )
    parser.add_argument("--data", required=True, help="Path to synthesized year-book.json")
    parser.add_argument("--digest", default="", help="Optional path to scan-digest.json for deterministic calendar/stats hydration")
    parser.add_argument("--out", default="", help="Output HTML file path (optional when --check is set)")
    parser.add_argument("--template", default="paper-journal", help="Template name under templates/ (default: paper-journal)")
    parser.add_argument("--check", action="store_true", help="Run privacy/layout lint only without writing HTML")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any lint warnings remain")
    parser.add_argument("--allow-leaks", action="store_true", help="Proceed despite hard privacy leak detections (not recommended)")
    args = parser.parse_args()

    if not args.check and not args.out:
        parser.error("--out is required unless --check is set")

    skill_root = Path(__file__).resolve().parent.parent
    try:
        raw_data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[error] Invalid JSON in {args.data}: {exc}", file=sys.stderr)
        sys.exit(2)

    if not isinstance(raw_data, dict):
        print(f"[error] Root of {args.data} must be a JSON object", file=sys.stderr)
        sys.exit(2)

    icons = load_icons_manifest(skill_root)
    errors, warnings = lint_year_book(raw_data, icons)

    for msg in errors:
        print(f"[ERROR] {msg}", file=sys.stderr)
    for msg in warnings:
        print(f"[WARN]  {msg}", file=sys.stderr)

    if errors and not args.allow_leaks:
        print(f"[blocked] Found {len(errors)} hard privacy error(s); fix year-book.json and re-run.", file=sys.stderr)
        sys.exit(2)
    if args.strict and warnings:
        print(f"[blocked] Found {len(warnings)} lint warning(s) under --strict; fix year-book.json and re-run.", file=sys.stderr)
        sys.exit(2)

    if args.check:
        print(f"[ai-flipyear check] OK ({len(errors)} errors, {len(warnings)} warnings)")
        return

    template_path = skill_root / "templates" / f"{args.template}.html"
    if not template_path.exists():
        print(f"[error] Template not found: {template_path}", file=sys.stderr)
        sys.exit(1)

    digest = json.loads(Path(args.digest).read_text(encoding="utf-8")) if args.digest and Path(args.digest).exists() else None
    audio = load_audio_manifest(skill_root)

    data = hydrate_and_normalize(raw_data, digest, icons)

    template_html = template_path.read_text(encoding="utf-8")
    if DATA_PLACEHOLDER not in template_html:
        print(f"[error] Placeholder {DATA_PLACEHOLDER} missing in {template_path}", file=sys.stderr)
        sys.exit(1)

    json_payload = json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")
    out_html = template_html.replace(DATA_PLACEHOLDER, f"window.__AI_FLIPYEAR_DATA__ = {json_payload};", 1)

    if ICONS_PLACEHOLDER in out_html:
        icons_payload = json.dumps(icons, ensure_ascii=False).replace("</", "<\\/")
        out_html = out_html.replace(ICONS_PLACEHOLDER, f"window.__AI_FLIPYEAR_ICONS__ = {icons_payload};", 1)

    if AUDIO_PLACEHOLDER in out_html:
        audio_payload = json.dumps(audio, ensure_ascii=False).replace("</", "<\\/")
        out_html = out_html.replace(AUDIO_PLACEHOLDER, f"window.__AI_FLIPYEAR_AUDIO__ = {audio_payload};", 1)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(out_html, encoding="utf-8")

    print(
        f"[ai-flipyear v3] Built flipbook -> {out_path} ({out_path.stat().st_size:,} bytes)\n"
        f"  Lint: {len(errors)} errors, {len(warnings)} warnings\n"
        f"  Icons bundled: {len(icons.get('harnesses', {}))} harnesses + {len(icons.get('models', {}))} models\n"
        f"  Audio bundled: {len(audio.get('tracks', []))} Lyria 4 BGM tracks"
    )


if __name__ == "__main__":
    main()
