#!/usr/bin/env python3
"""
AI FlipYear Local Log Scanner & Privacy Redactor v2.0 (Zero external dependencies).

Covers 28 mainstream local AI coding & chat harnesses and separates Harness
(tool/workbench) analytics from Model (LLM family & exact model) analytics,
emitting a compact, strictly pre-redacted annual digest JSON.

Supported Harnesses:
  Claude Code, Claude Desktop, Codex, Antigravity, Pi, Grok, Kimi Code, Cindy,
  Qoder, Qoder CN, Cursor, Gemini CLI, OpenCode, Factory (Droid), Amp, Zed,
  OpenClaw, VS Code Copilot Chat, WorkBuddy, CodeBuddy,
  Windsurf, Trae, Kiro, Hermes, T3Code, OMP, CommandCode, Devin.
"""

from __future__ import annotations

import argparse
import calendar
import glob
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Privacy Redaction & Automated-Prompt Filtering
# ---------------------------------------------------------------------------

RE_CODE_BLOCK = re.compile(r"```[\s\S]*?```", re.MULTILINE)
RE_XML_NOISE = re.compile(
    r"<(?:SYSTEM_MESSAGE|ADDITIONAL_METADATA|USER_SETTINGS_CHANGE|environment_context|instructions|"
    r"ide_opened_file|ide_selection|system-reminder|command-message|command-name|command-args|"
    r"local-command-stdout|local-command-caveat|attached_files|context|task-notification|"
    r"teammate-message|bash-notification|artifact-view-context|user_info)[^>]*>[\s\S]*?</[^>]+>",
    re.IGNORECASE,
)
RE_SELF_CLOSING_XML = re.compile(r"<[a-zA-Z0-9_\-]+(?:\s+[^>]*)?/>")
RE_USER_REQ_WRAP = re.compile(r"</?(?:USER_REQUEST|user_query)>", re.IGNORECASE)
RE_SECRETS = [
    re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
    re.compile(r"(?i)(?:api[_-]?key|secret|token|password|passwd|bearer)\s*[:=]\s*['\"]?[A-Za-z0-9_\-\./+=]{8,}['\"]?"),
]
RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
RE_URL = re.compile(r"https?://[^\s<>'\"\]\)]+")
RE_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b")
RE_CN_PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
RE_UNIX_PATH = re.compile(
    r"(?:/private)?(?:/Users/[^/\s]+|/home/[^/\s]+|/var/[^/\s]+|/tmp/[^/\s]+|/opt/[^/\s]+)(?:/[^\s'\"`,;)}\]]*)*"
)
RE_WIN_PATH = re.compile(r"[A-Za-z]:\\(?:Users\\[^\\\s]+|[^\s'\"`,;)}\]]+)(?:\\[^\s'\"`,;)}\]]*)*")
RE_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
RE_LONG_HEX = re.compile(r"\b[0-9a-fA-F]{24,}\b")
RE_WHITESPACE = re.compile(r"\s+")
RE_SKILL_MD = re.compile(r"skills/([a-zA-Z0-9_\-]+)/SKILL\.md")
RE_SKILL_TOOL = re.compile(r'"name"\s*:\s*"Skill"[^}]{0,220}"skill"\s*:\s*"([^"]+)"')
RE_SLASH_CMD = re.compile(r"<command-name>/([a-zA-Z0-9_\-:]+)</command-name>")
IGNORED_SLASH_CMDS = {
    "clear", "compact", "login", "logout", "exit", "quit", "help", "model",
    "status", "cost", "resume", "config", "init", "memory", "mcp", "hooks",
    "permissions", "doctor", "bug", "review", "vim", "terminal-setup", "fast",
    "effort", "plan", "tasks", "context", "usage", "rename", "export", "ide",
}

AUTOMATED_PREFIXES = (
    "<task-notification>",
    "<teammate-message",
    "<artifact-content-authored-by-others",
    "<artifact-view-context",
    "<system-reminder>",
    "<system_instruction>",
    "<local-command-",
    "<command-name>",
    "<bash-notification>",
    "<bash-input>",
    "<wake ",
    "<user_info>",
    "<agent_identity",
    "<recommended_plugins>",
    "<environment_context>",
    "<permissions instructions>",
    "<collaboration_mode>",
    "<INSTRUCTIONS>",
    "# AGENTS.md instructions",
    "<turn_aborted>",
    "New message received:",
    "New messages received:",
    "The user sent a message while you were working:",
    "No new messages while you were away.",
    "Generate a concise tab title for this chat.",
    "The app was quit while you were working.",
    "This session is being continued from a previous conversation",
    "Base directory for this skill:",
    "[Request interrupted by user",
    "[cron:",
    "The summarized conversation",
    "Respond to greeting",
    "Reply with exactly one word:",
)

TRIVIAL_TOPIC_STRINGS = {
    "start.", "start", "继续", "可以", "好的", "ok", "yes", "hi", "hello", "/login",
    "确认", "搞定", "谢谢", "嗯", "好", "行", "收到", "ping", "pong",
}

AUTOMATED_TURN_ORIGINS = {"task_notification", "scheduled", "peer", "system", "hook", "subagent"}
AUTOMATED_PROMPT_SOURCES = {"system", "subagent", "task_notification", "hook"}

HOME_USER = Path.home().name

HARNESS_LABELS = {
    "claude-code": "Claude Code",
    "claude-desktop": "Claude Desktop",
    "codex": "Codex",
    "antigravity": "Antigravity",
    "pi": "Pi",
    "grok": "Grok",
    "kimi-code": "Kimi Code",
    "cindy": "Cindy",
    "qoder": "Qoder",
    "qoder-cn": "Qoder CN",
    "cursor": "Cursor",
    "gemini-cli": "Gemini CLI",
    "opencode": "OpenCode",
    "factory": "Factory (Droid)",
    "amp": "Amp",
    "zed": "Zed",
    "openclaw": "OpenClaw",
    "vscode": "VS Code Copilot",
    "workbuddy": "WorkBuddy",
    "codebuddy": "CodeBuddy",
    "windsurf": "Windsurf",
    "trae": "Trae",
    "kiro": "Kiro",
    "hermes": "Hermes",
    "t3code": "T3Code",
    "omp": "OMP",
    "commandcode": "CommandCode",
    "devin": "Devin",
}


def is_automated_user_text(raw: str) -> bool:
    s = RE_USER_REQ_WRAP.sub(" ", raw).lstrip()
    if not s:
        return True
    for p in AUTOMATED_PREFIXES:
        if s.startswith(p):
            return True
    if re.match(r"^\[[A-Za-z0-9_-]+\s+inbox notice:", s, re.IGNORECASE):
        return True
    if s.lower() in ("start.", "start"):
        return True
    return False


def redact_text(text: str, max_len: int = 150) -> str:
    if not text:
        return ""
    s = str(text)
    if is_automated_user_text(s):
        return ""
    s = RE_XML_NOISE.sub(" ", s)
    s = RE_SELF_CLOSING_XML.sub(" ", s)
    s = RE_USER_REQ_WRAP.sub(" ", s)
    s = RE_CODE_BLOCK.sub(" [代码片段] ", s)
    for pat in RE_SECRETS:
        s = pat.sub("[密钥]", s)
    s = RE_URL.sub("[链接]", s)
    s = RE_EMAIL.sub("[邮箱]", s)
    s = RE_IPV4.sub("[内网地址]", s)
    s = RE_CN_PHONE.sub("[手机号]", s)
    s = RE_UNIX_PATH.sub("[本地路径]", s)
    s = RE_WIN_PATH.sub("[本地路径]", s)
    s = RE_UUID.sub("[ID]", s)
    s = RE_LONG_HEX.sub("[哈希]", s)
    if HOME_USER and len(HOME_USER) >= 3:
        s = re.sub(re.escape(HOME_USER), "[用户]", s, flags=re.IGNORECASE)
    s = RE_WHITESPACE.sub(" ", s).strip()
    if not s or len(s) < 2:
        return ""
    if s.startswith(("[本地路径]", "The summarized conversation")):
        return ""
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def is_substantive_topic(redacted: str) -> bool:
    if not redacted or len(redacted) < 6:
        return False
    low = redacted.lower().strip()
    if low in TRIVIAL_TOPIC_STRINGS:
        return False
    clean = re.sub(r"\[[^\]]+\]", "", redacted).strip()
    return len(clean) >= 6


def anonymize_workspace(cwd: Optional[str]) -> Optional[str]:
    if not cwd:
        return None
    low = cwd.lower()
    if any(k in low for k in ("skill", "agent", "claude", "codex", "mcp", "prompt", "bot")):
        return "AI Agent / 自动化"
    if any(k in low for k in ("web", "front", "react", "next", "vue", "ui", "design", "site", "blog")):
        return "Web / 前端界面"
    if any(k in low for k in ("ios", "android", "swift", "flutter", "mobile", "app")):
        return "移动端应用"
    if any(k in low for k in ("doc", "note", "obsidian", "wiki", "write", "report")):
        return "文档与知识库"
    if any(k in low for k in ("infra", "ops", "deploy", "docker", "k8s", "cloud", "worker", "server", "api", "backend")):
        return "后端与云服务"
    h = hashlib.sha1(cwd.encode("utf-8", errors="ignore")).hexdigest()[:4].upper()
    return f"独立项目#{h}"


# ---------------------------------------------------------------------------
# Model Normalization & Vendor Classification
# ---------------------------------------------------------------------------

def normalize_model_name(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    s = str(name).strip()
    if not s or s.startswith("<") or s.lower() in ("synthetic", "unknown", "none", "auto", "default", "codex-auto-review", "gemini-flash-worker-agy"):
        return None
    s = re.sub(r"^(?:auto/|models/|anthropic/|openai/|google/|xai/|workbuddy/|imported/|antigravity/|grok/|moonshot/|deepseek/|modal-qwen/|kimi-code/|kimi-platform/)+", "", s, flags=re.IGNORECASE)
    s = re.sub(r"@\d+[km]$", "", s, flags=re.IGNORECASE)
    s = re.sub(r"-\d{8}$", "", s)
    low = s.lower()
    if low in ("k3", "k3-1", "k3.1", "k3-256k", "kimi-for-coding", "kimi-k3-1", "kimi-k3-256k"):
        return "kimi-k3"
    if low == "k2.5":
        return "kimi-k2.5"
    return s[:48]


def classify_model_vendor(model: str) -> str:
    low = model.lower()
    if any(k in low for k in ("claude", "opus", "sonnet", "haiku", "fable")):
        return "anthropic"
    if any(k in low for k in ("gpt", "codex", "o1", "o3", "o4")):
        return "openai"
    if any(k in low for k in ("gemini", "neon", "carbon", "hydrogen", "gemma")):
        return "google"
    if "grok" in low:
        return "xai"
    if "kimi" in low or low.startswith("k2") or low.startswith("k3"):
        return "moonshot"
    if "deepseek" in low:
        return "deepseek"
    if "qwen" in low:
        return "qwen"
    if "glm" in low:
        return "zhipu"
    if "minimax" in low:
        return "minimax"
    return "other"


def pretty_model_name(model: str) -> str:
    low = model.lower()
    # Friendly display while preserving exact model identity
    replacements = [
        (r"^claude-opus-(\d+)-(\d+)(?:[-@].+)?$", r"Claude Opus \1.\2"),
        (r"^claude-sonnet-(\d+)-(\d+)(?:[-@].+)?$", r"Claude Sonnet \1.\2"),
        (r"^claude-haiku-(\d+)-(\d+)(?:[-@].+)?$", r"Claude Haiku \1.\2"),
        (r"^claude-fable-(\d+)-(\d+)(?:[-@].+)?$", r"Claude Fable \1.\2"),
        (r"^gemini-4-neon(?:-.+)?$", "Gemini 4 Neon"),
        (r"^gemini-4-carbon(?:-.+)?$", "Gemini 4 Carbon"),
        (r"^gemini-4-hydrogen(?:-.+)?$", "Gemini 4 Hydrogen"),
        (r"^gemini-4-argon(?:-.+)?$", "Gemini 4 Argon"),
        (r"^gemini-3\.8-flash(?:-.+)?$", "Gemini 3.8 Flash"),
        (r"^gemini-3\.1-pro(?:-preview)?$", "Gemini 3.1 Pro"),
        (r"^gemini-3-flash(?:-preview)?$", "Gemini 3 Flash"),
        (r"^gemini-2\.5-pro$", "Gemini 2.5 Pro"),
        (r"^gpt-(.+)$", r"GPT-\1"),
        (r"^grok-4\.7-build-fast$", "Grok 4.7 Fast"),
        (r"^grok-(.+)$", r"Grok \1"),
        (r"^kimi-k3$", "Kimi K3"),
        (r"^kimi-(.+)$", r"Kimi \1"),
        (r"^deepseek-v(.+)$", r"DeepSeek V\1"),
        (r"^deepseek-(.+)$", r"DeepSeek \1"),
        (r"^qwen(.+)$", r"Qwen\1"),
        (r"^glm-(.+)$", r"GLM-\1"),
    ]
    for pat, rep in replacements:
        if re.match(pat, low):
            return re.sub(pat, rep, low, flags=re.IGNORECASE)
    return model


def canonical_model_group(model: str) -> str:
    """Group effort/tier variants like gemini-4-neon-high & gemini-4-neon-xhigh under Gemini 4 Neon."""
    return pretty_model_name(model)


# ---------------------------------------------------------------------------
# Model migration (模型迁移): shared by scan.py and build.py --digest
# ---------------------------------------------------------------------------

VENDOR_FAMILY = {
    "anthropic": "Claude", "openai": "GPT", "google": "Gemini", "xai": "Grok", "moonshot": "Kimi",
    "deepseek": "DeepSeek", "qwen": "Qwen", "zhipu": "GLM", "minimax": "MiniMax",
}


def derive_model_migration(
    months: List[Dict[str, Any]],
    models_breakdown: Optional[List[Dict[str, Any]]] = None,
    multi_vendor_days: Optional[int] = None,
    peak_multi_vendor_day: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Monthly leading vendor (or harness when no model was logged), switches and a persona.

    Reads `months[].model_mix` (sessions + turns, every model) when present, otherwise the
    legacy `months[].top_models` (turns, top 5). Turn counts are only compared within a month
    because harnesses log turns differently (Codex ~1 per session, Claude Code per reply).
    Ties and months under 5 messages keep last month's leader so noise never fakes a switch.
    """
    by_m = {int(m.get("month") or 0): m for m in months or [] if isinstance(m, dict)}

    def model_rows(mo: Dict[str, Any]) -> List[Tuple[str, str, float]]:
        mix = [r for r in (mo.get("model_mix") or []) if isinstance(r, dict) and r.get("name")]
        if mix:
            ts = sum(float(r.get("sessions") or 0) for r in mix) or 1.0
            tt = sum(float(r.get("turns") or 0) for r in mix) or 1.0
            return [(r["name"], r.get("vendor") or classify_model_vendor(r["name"]),
                     float(r.get("sessions") or 0) / ts + float(r.get("turns") or 0) / tt) for r in mix]
        # Legacy digests only carry turns: estimate sessions with each model's yearly sessions/turns
        # ratio so the blend matches the model_mix path (Codex logs ~1 turn per session).
        top = [r for r in (mo.get("top_models") or []) if isinstance(r, dict) and r.get("name")]
        est = [float(r.get("turns") or 1) * ratio.get(r["name"], 1.0) for r in top]
        ts, tt = sum(est) or 1.0, sum(float(r.get("turns") or 1) for r in top) or 1.0
        return [(r["name"], r.get("vendor") or classify_model_vendor(r["name"]), e / ts + float(r.get("turns") or 1) / tt) for r, e in zip(top, est)]

    ratio = {m["name"]: max(1, int(m.get("sessions") or 0)) / max(1, int(m.get("turns") or 0))
             for m in models_breakdown or [] if isinstance(m, dict) and m.get("name") and m.get("turns")}

    def version(name: str) -> float:
        v = re.search(r"(\d+(?:\.\d+)?)", name.replace("-", " ").replace("V", " "))
        return float(v.group(1)) if v else 0.0

    basis = "model" if any(model_rows(m) for m in by_m.values()) else "harness"

    def rows_of(mo: Dict[str, Any]) -> List[Tuple[str, str, float]]:
        if basis == "model":
            return model_rows(mo)
        return [(h.get("label") or h["id"], h["id"], float(h.get("messages") or 0) + float(h.get("sessions") or 0))
                for h in (mo.get("harnesses") or []) if isinstance(h, dict) and h.get("id")]

    out_months: List[Dict[str, Any]] = []
    prev: Optional[Dict[str, Any]] = None
    for mn in range(1, 13):
        mo = by_m.get(mn, {})
        um = int(mo.get("user_messages") or 0)
        rows = [r for r in rows_of(mo) if r[2] > 0]
        if not rows:
            out_months.append({"month": mn, "status": "quiet" if um == 0 and not mo.get("sessions") else "none"})
            continue
        tot = sum(r[2] for r in rows)
        keys: Dict[str, float] = defaultdict(float)
        best_model: Dict[str, Tuple[str, float]] = {}
        for name, key, sc in rows:
            keys[key] += sc
            if key not in best_model or sc > best_model[key][1]:
                best_model[key] = (name, sc)
        ranked = sorted(keys.items(), key=lambda kv: kv[1], reverse=True)
        top_key, top_sc = ranked[0]
        status = "lead"
        if prev and prev["key"] != top_key and (um < 5 or keys.get(prev["key"], 0) >= top_sc):
            top_key, status = prev["key"], "carry"
        leader = best_model[top_key][0] if top_key in best_model else prev["leader"]
        entry = {
            "month": mn, "status": status, "key": top_key, "leader": leader,
            "share_pct": round(keys.get(top_key, 0) / tot * 100),
            "mix": [{"key": k, "pct": round(v / tot * 100, 1)} for k, v in ranked[:4]],
        }
        out_months.append(entry)
        prev = entry

    keyed = [m for m in out_months if m.get("key")]
    if not keyed:
        return None
    switches = []
    seen = {keyed[0]["key"]}
    for a, b in zip(keyed, keyed[1:]):
        if a["key"] != b["key"]:
            kind = "return" if b["key"] in seen else "vendor"
        elif basis == "model" and version(b["leader"]) > version(a["leader"]):
            kind = "upgrade"  # same vendor, newer version (GPT-5.4 -> 5.5); Opus <-> Sonnet is no switch
        else:
            continue
        seen.add(b["key"])
        switches.append({"month": b["month"], "from": a["leader"], "to": b["leader"], "from_key": a["key"], "to_key": b["key"], "kind": kind})

    v_sw = sum(1 for s in switches if s["kind"] in ("vendor", "return"))
    ups = sum(1 for s in switches if s["kind"] == "upgrade")
    returns = sum(1 for s in switches if s["kind"] == "return")
    flings = [m["name"] for m in (models_breakdown or []) if isinstance(m, dict) and 0 < int(m.get("sessions") or 0) <= 2 and int(m.get("turns") or 0) <= 10] if basis == "model" else []
    active_days = sum(int(m.get("active_days") or 0) for m in by_m.values())
    mvd = int(multi_vendor_days or 0)

    fam = (lambda k: VENDOR_FAMILY.get(k, k)) if basis == "model" else (lambda k: next((m["leader"] for m in keyed if m["key"] == k), k))
    first, last = keyed[0], keyed[-1]
    if basis == "model" and v_sw <= 1 and mvd >= 10 and active_days and mvd / active_days >= 0.4:
        persona, persona_en = "端水大师", "BALANCE MASTER"
        n_v = len((peak_multi_vendor_day or {}).get("vendors") or []) or 2
        verdict = f"{mvd} 天同开 {n_v} 家模型，这碗水端得比谁都平"
    elif v_sw == 0 and ups == 0:
        persona, persona_en = "从一而终派", "ONE AND ONLY"
        span = f"{first['month']}–{last['month']} 月" if first["month"] != last["month"] else f"整个 {first['month']} 月"
        only = first["leader"] if len({m["leader"] for m in keyed}) == 1 else f"{fam(first['key'])} 一家"
        verdict = f"{span}只认 {only}，从没动摇"
    elif v_sw == 0:
        persona, persona_en = "同门升代派", "LOYAL UPGRADER"
        verdict = f"型号换了 {ups} 代，从没出过 {fam(first['key'])} 家门"
    elif v_sw == 1:
        persona, persona_en = "半路换阵派", "ONE BIG SWITCH"
        sw = next(s for s in switches if s["kind"] in ("vendor", "return"))
        verdict = f"{sw['from']} 陪到 {sw['month'] - 1} 月，{sw['to']} 接班"
    else:
        persona, persona_en = "模型迁徙家", "SERIAL SWITCHER"
        route = [fam(keyed[0]["key"])] + [fam(s["to_key"]) for s in switches if s["kind"] in ("vendor", "return")]
        verdict = f"全年迁移 {v_sw} 次：{' → '.join(route)}"

    return {
        "basis": basis,
        "months": out_months,
        "switches": switches,
        "vendor_switches": v_sw,
        "upgrades": ups,
        "returns": returns,
        "flings": flings[:6],
        "multi_vendor_days": multi_vendor_days,
        "peak_multi_vendor_day": peak_multi_vendor_day,
        "persona": persona,
        "persona_en": persona_en,
        "verdict": verdict,
    }


# ---------------------------------------------------------------------------
# Timestamp & Content Helpers
# ---------------------------------------------------------------------------

LOCAL_TZ = datetime.now().astimezone().tzinfo


def parse_ts(val: Any) -> Optional[datetime]:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        if v <= 0:
            return None
        if v > 1e14:
            v /= 1e6
        elif v > 1e11:
            v /= 1e3
        try:
            return datetime.fromtimestamp(v, tz=timezone.utc).astimezone(LOCAL_TZ)
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        if s.isdigit():
            return parse_ts(int(s))
        try:
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=LOCAL_TZ)
            else:
                dt = dt.astimezone(LOCAL_TZ)
            return dt
        except ValueError:
            return None
    return None


def extract_text_from_content(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                t = item.get("type")
                if t in ("text", "input_text", "output_text", None):
                    txt = item.get("text") or item.get("content") or ""
                    if isinstance(txt, str):
                        parts.append(txt)
        return "\n".join(parts)
    if isinstance(content, dict):
        return str(content.get("text") or content.get("content") or "")
    return ""


def open_sqlite_ro(path: str) -> Optional[sqlite3.Connection]:
    if not os.path.exists(path):
        return None
    try:
        uri = "file:" + urllib.parse.quote(os.path.abspath(path)) + "?mode=ro&immutable=1"
        return sqlite3.connect(uri, uri=True, timeout=2.0)
    except Exception:
        try:
            return sqlite3.connect(path, timeout=2.0)
        except Exception:
            return None


def get_app_support_dirs(home: Path, app_name: str) -> List[Path]:
    sys_name = platform.system()
    dirs = []
    if sys_name == "Darwin":
        dirs.append(home / "Library" / "Application Support" / app_name)
    elif sys_name == "Windows":
        for env in ("APPDATA", "LOCALAPPDATA"):
            val = os.environ.get(env)
            if val:
                dirs.append(Path(val) / app_name)
    else:
        dirs.append(home / ".config" / app_name)
        dirs.append(home / ".local" / "share" / app_name)
    return [d for d in dirs if d.exists()]


CATCHPHRASE_PATTERNS = [
    "帮我", "看一下", "为什么", "直接", "继续", "先别", "不要", "可以", "重构",
    "排查", "修复", "优化", "验证", "测试", "总结", "分析", "怎么", "能不能",
    "再看看", "对比", "确认", "搞定", "加一个", "去掉", "改一下", "太好了",
    "一步步", "第一性原理", "先规划", "别急", "提交", "部署", "复现", "收口",
]


def collect_catchphrases(redacted_text: str, counter: Counter):
    if not redacted_text:
        return
    clean = re.sub(r"\[[^\]]+\]", "", redacted_text).strip()
    if not clean:
        return
    for kw in CATCHPHRASE_PATTERNS:
        if kw in clean:
            counter[kw] += 1


def classify_action_tool(name: str) -> Optional[str]:
    low = name.lower()
    if any(k in low for k in ("bash", "shell", "exec", "run_command", "terminal", "command")):
        return "shell_commands"
    if any(k in low for k in ("edit", "write", "replace", "patch", "apply_diff", "multiedit")):
        return "file_edits"
    if any(k in low for k in ("read", "view", "grep", "find", "glob", "ls", "search")):
        return "file_reads"
    if any(k in low for k in ("web", "fetch", "browser", "search_web")):
        return "web_actions"
    return None


def sample_month_topics(topics_by_day: Dict[int, List[str]], limit: int = 30) -> List[Dict[str, Any]]:
    if not topics_by_day:
        return []
    days = sorted(topics_by_day.keys())
    out: List[Dict[str, Any]] = []
    idx = 0
    while len(out) < limit:
        progressed = False
        for d in days:
            arr = topics_by_day[d]
            if idx < len(arr):
                out.append({"day": d, "text": arr[idx]})
                progressed = True
                if len(out) >= limit:
                    break
        if not progressed:
            break
        idx += 1
    out.sort(key=lambda x: x["day"])
    return out


# ---------------------------------------------------------------------------
# Unified Aggregator (Dual Harness + Model Analytics)
# ---------------------------------------------------------------------------

# Human-resonance regexes (tone, offbeat contrast, prompt style)
RE_TONE_PRAISE = re.compile(
    r"(?:谢谢|感谢|辛苦了|太棒|真棒|真牛|牛逼|好厉害|完美|很好用|太好用了|不错哦|干得漂亮|thanks|thank you|awesome|great job)",
    re.IGNORECASE,
)
RE_TONE_PUSHBACK = re.compile(
    r"(?:不对|重来|重新生成|重新做|不是这样|搞错了|又错了|别这样|太丑|不好看|还是错|不是我要的|改一下吧|redo|try again|that'?s wrong)",
    re.IGNORECASE,
)
RE_TONE_GREENLIGHT = re.compile(
    r"^(?:可以|行|好的?|继续|按你说的|就这样|按你的推荐来|按你的建议来|同意|没问题|直接开始|开工|ok|okay|yes|go ahead|lgtm|ship it)[!！。.~～]?$",
    re.IGNORECASE,
)
RE_WORK_TECH = re.compile(
    r"(?:git|api|bug|sql|pr\b|tsx?|jsx?|py\b|css|html|json|http|ssh|docker|k8s|npm|pip|cli|mcp|sdk|llm|token|prompt|agent|skill|repo|commit|branch|merge|deploy|build|test|debug|lint|script|worker|cloudflare|gcp|aws|xcode|adb|代码|报错|接口|重构|部署|测试|脚本|编译|文档|需求|排期|周报|会议|评审|数据库|服务器|日志|配置|仓库|分支|合并|组件|样式|页面|前端|后端|模型|提示词|发布|报错|终端|进程|端口)",
    re.IGNORECASE,
)
RE_OFFBEAT_FUN = re.compile(
    r"(?:画|小狗|猫咪|猫粮|宠物|木鱼|游戏|做饭|菜谱|吃什么|美食|旅行|旅游|酒店|机票|礼物|电影|音乐|首歌|小说|故事|起名|健身|咖啡|茶|拍照|穿搭|推荐一部|跑团|桌游|漫画|星座|做梦|周末去|吵架|安慰|夸夸|写诗|段子|笑话|像素|盲盒|吧唧|手办|吉他|钢琴|摄影|花束|星座)",
    re.IGNORECASE,
)
RE_QUESTION = re.compile(r"[?？]|^(?:怎么|为什么|啥是|什么是|有没有|能不能|是不是|哪里|请问|how |why |what )", re.IGNORECASE)


class Aggregator:
    def __init__(self, year: int, dedup_enabled: bool = True, dedup_owner: str = "auto"):
        self.year = year
        self.dedup_enabled = dedup_enabled
        self.dedup_owner = dedup_owner  # "auto" | "wrapper" | "native"
        self.session_owner_overrides: Dict[Tuple[str, str], Tuple[str, str]] = {}
        self.ingested_native_sids: set = set()
        self.native_session_last_dt: Dict[Tuple[str, str], datetime] = {}
        self._merged_sdk_sessions: set = set()
        self._deduped_sessions: set = set()
        self.fp_min_text: Dict[Tuple[int, str], Tuple[str, str]] = {}
        self.fp_long_text: Dict[str, Tuple[str, str]] = {}
        self.session_dup_matches: Dict[str, Counter] = defaultdict(Counter)
        self.session_dup_target: Dict[str, str] = {}
        self.canonical_last_dt: Dict[str, datetime] = {}
        self.canonical_has_assistant: set = set()
        self.dedup_stats: Dict[str, Any] = {
            "enabled": dedup_enabled,
            "owner_policy": dedup_owner,
            "wrapper_sdk_merged": 0,
            "wrapper_internal_deduped": 0,
            "cross_harness_msgs_skipped": 0,
            "cross_harness_sessions_deduped": 0,
            "pairs": Counter(),
        }
        self.harnesses_detected: Dict[str, Dict[str, Any]] = {}
        self.harness_stats: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {
                "sessions": set(),
                "user_messages": 0,
                "assistant_messages": 0,
                "tokens": 0,
                "models": Counter(),
                "active_days": set(),
                "active_months": set(),
            }
        )
        self.model_stats: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {
                "raw_variants": Counter(),
                "vendor": "other",
                "sessions": set(),
                "turns": 0,
                "tokens": 0,
                "active_months": set(),
                "harnesses": Counter(),
            }
        )
        self.all_sessions: set = set()
        self.all_active_days: set = set()
        self.hourly: Counter = Counter()
        self.weekday: Counter = Counter()
        self.day_counts: Counter = Counter()
        self.day_harnesses: Dict[str, Counter] = defaultdict(Counter)
        self.day_vendors: Dict[str, set] = defaultdict(set)
        self.day_snippets: Dict[str, List[str]] = defaultdict(list)
        self.action_tools: Counter = Counter()
        self.action_buckets: Counter = Counter()
        self.domains: Counter = Counter()
        self.short_phrases: Counter = Counter()
        self.repeated_directives: Counter = Counter()
        self.style_samples: List[str] = []
        self.skill_sessions: Dict[str, set] = defaultdict(set)
        self.night_total_count = 0
        self.night_events: List[Tuple[int, str, str, str]] = []
        self.total_user_messages = 0
        self.total_assistant_messages = 0
        self.total_tokens = 0
        self.total_input_tokens = 0
        self.total_cache_read_tokens = 0
        self.total_cache_write_tokens = 0
        self.total_output_tokens = 0
        self.total_unsplit_tokens = 0
        self.early_prompts: List[Tuple[str, str, str]] = []  # (date, harness, text)
        self.late_prompts: List[Tuple[str, str, str]] = []
        # Human-resonance signal miners (for vivid, non-generic insights)
        self.session_traces: Dict[str, Dict[str, Any]] = {}
        self.tone_counts: Counter = Counter()
        self.tone_samples: Dict[str, List[str]] = {"praise": [], "pushback": []}
        self.offbeat_priority: Dict[int, List[Tuple[str, str, str]]] = defaultdict(list)  # month -> [(date, harness, text)]
        self.offbeat_general: Dict[int, List[Tuple[str, str, str]]] = defaultdict(list)
        self.msg_len_by_month: Dict[int, List[int]] = {m: [0, 0] for m in range(1, 13)}  # [sum_chars, count] (trimmed <=2000)
        self.authored_lens: List[int] = []
        self.pasted_dump_msgs = 0
        self.question_msgs = 0
        self.short_cmd_msgs = 0
        self.mid_dialog_msgs = 0
        self.long_brief_msgs = 0
        self.shortest_prompts: Counter = Counter()
        self.longest_prompt: Optional[Tuple[int, str, str, str]] = None

        self.months: Dict[int, Dict[str, Any]] = {}
        for m in range(1, 13):
            self.months[m] = {
                "sessions": set(),
                "user_messages": 0,
                "assistant_messages": 0,
                "tokens": 0,
                "output_tokens": 0,
                "cache_read_tokens": 0,
                "daily_counts": Counter(),
                "harnesses": Counter(),
                "harness_sessions": defaultdict(set),
                "models": Counter(),
                "model_sessions": defaultdict(set),
                "night_sessions": set(),
                "night_events": [],
                "catchphrases": Counter(),
                "topics_by_day": defaultdict(list),
            }

    def register_owner_override(self, native_harness: str, native_sid: str, target_harness: str, link_kind: str):
        if not self.dedup_enabled or not native_harness or not native_sid or not target_harness:
            return
        if native_harness == target_harness:
            return
        self.session_owner_overrides[(native_harness, str(native_sid))] = (target_harness, link_kind)

    def resolve_owner(self, harness: str, session_id: str, dt: Optional[datetime] = None) -> str:
        raw_key = (harness, str(session_id))
        self.ingested_native_sids.add(raw_key)
        if dt is not None:
            prev = self.native_session_last_dt.get(raw_key)
            if prev is None or dt > prev:
                self.native_session_last_dt[raw_key] = dt
        if not self.dedup_enabled:
            return harness
        ov = self.session_owner_overrides.get(raw_key)
        if not ov:
            return harness
        eff_harness, link_kind = ov
        if raw_key not in self._merged_sdk_sessions:
            self._merged_sdk_sessions.add(raw_key)
            self.dedup_stats["wrapper_sdk_merged"] += 1
            self.dedup_stats["pairs"][f"{eff_harness} <- {harness} ({link_kind})"] += 1
        return eff_harness

    def _check_cross_harness_dup(self, harness: str, sid: str, dt: datetime, redacted_text: str) -> bool:
        """Detect cross-harness duplicated / imported user messages via time+text & long-text fingerprints."""
        if not self.dedup_enabled:
            return False
        norm = re.sub(r"[\s\W_]+", "", redacted_text.lower())
        if len(norm) < 4:
            return False
        min_bucket = int(dt.timestamp() // 60)
        short_hash = hashlib.sha1(norm[:80].encode("utf-8", errors="ignore")).hexdigest()[:12]

        matched_other: Optional[Tuple[str, str]] = None
        for delta in (0, -1, 1):
            hit = self.fp_min_text.get((min_bucket + delta, short_hash))
            if hit and hit[0] != harness:
                other_h, other_sid = hit
                if len(norm) >= 10 or self.session_dup_target.get(sid) == other_sid or self.session_dup_matches[sid].get(other_sid, 0) >= 1:
                    matched_other = (other_h, other_sid)
                    break

        long_hash = None
        if matched_other is None and len(norm) >= 20:
            long_hash = hashlib.sha1(norm[:120].encode("utf-8", errors="ignore")).hexdigest()[:14]
            hit = self.fp_long_text.get(long_hash)
            if hit and hit[0] != harness:
                other_h, other_sid = hit
                self.session_dup_matches[sid][other_sid] += 1
                if len(norm) >= 48 or self.session_dup_matches[sid][other_sid] >= 2:
                    matched_other = (other_h, other_sid)

        if matched_other is not None:
            other_h, other_sid = matched_other
            self.session_dup_target[sid] = other_sid
            self.dedup_stats["cross_harness_msgs_skipped"] += 1
            if sid not in self._deduped_sessions:
                self._deduped_sessions.add(sid)
                self.dedup_stats["cross_harness_sessions_deduped"] += 1
                self.dedup_stats["pairs"][f"{harness} ~= {other_h} (import_dedup)"] += 1
            return True

        # First-writer wins: register canonical fingerprints
        self.fp_min_text.setdefault((min_bucket, short_hash), (harness, sid))
        if len(norm) >= 20:
            if long_hash is None:
                long_hash = hashlib.sha1(norm[:120].encode("utf-8", errors="ignore")).hexdigest()[:14]
            self.fp_long_text.setdefault(long_hash, (harness, sid))
        prev_dt = self.canonical_last_dt.get(sid)
        if prev_dt is None or dt > prev_dt:
            self.canonical_last_dt[sid] = dt
        return False

    def _is_dup_session_covered(self, sid: str, dt: datetime, check_assistant: bool = False) -> bool:
        if not self.dedup_enabled:
            return False
        canon_sid = self.session_dup_target.get(sid)
        if not canon_sid:
            return False
        canon_last = self.canonical_last_dt.get(canon_sid)
        if canon_last is None:
            return False
        # Messages after canonical session end + 5 min are treated as genuine post-import continuations
        if dt > canon_last + timedelta(minutes=5):
            return False
        if check_assistant:
            return canon_sid in self.canonical_has_assistant
        return True

    def mark_harness_detected(self, harness_id: str, source_count: int):
        self.harnesses_detected[harness_id] = {
            "id": harness_id,
            "label": HARNESS_LABELS.get(harness_id, harness_id),
            "sources_found": source_count,
        }

    def add_skill_use(self, harness: str, session_id: str, skill_name: str):
        s = str(skill_name or "").strip().lstrip("/")
        if not s or len(s) > 48:
            return
        if ":" in s:
            s = s.split(":")[-1]
        if s.lower() in IGNORED_SLASH_CMDS or s.startswith((".", "_")):
            return
        eff_harness = self.resolve_owner(harness, session_id)
        self.skill_sessions[s].add(f"{eff_harness}:{session_id}")

    def _record_model(self, harness: str, sid: str, dt: datetime, raw_model: Optional[str], tokens: int = 0):
        norm = normalize_model_name(raw_model)
        if not norm:
            return
        group = canonical_model_group(norm)
        vendor = classify_model_vendor(norm)
        ms = self.model_stats[group]
        ms["vendor"] = vendor
        ms["raw_variants"][norm] += 1
        ms["sessions"].add(sid)
        ms["turns"] += 1
        if tokens > 0:
            ms["tokens"] += int(tokens)
        ms["active_months"].add(dt.month)
        ms["harnesses"][harness] += 1

        self.harness_stats[harness]["models"][group] += 1
        self.months[dt.month]["models"][group] += 1
        self.months[dt.month]["model_sessions"][group].add(sid)
        if vendor != "other":
            self.day_vendors[dt.strftime("%Y-%m-%d")].add(vendor)

    def add_session_meta(
        self,
        harness: str,
        session_id: str,
        dt: Optional[datetime],
        tokens: int = 0,
        model: Optional[str] = None,
        cwd: Optional[str] = None,
        title: Optional[str] = None,
    ):
        if not dt or dt.year != self.year:
            return
        harness = self.resolve_owner(harness, session_id, dt)
        sid = f"{harness}:{session_id}"
        if self._is_dup_session_covered(sid, dt):
            return
        self.all_sessions.add(sid)
        hs = self.harness_stats[harness]
        hs["sessions"].add(sid)
        date_str = dt.strftime("%Y-%m-%d")
        self.all_active_days.add(date_str)
        hs["active_days"].add(date_str)
        hs["active_months"].add(dt.month)
        m = self.months[dt.month]
        m["sessions"].add(sid)
        m["harness_sessions"][harness].add(sid)
        if tokens and tokens > 0:
            hs["tokens"] += int(tokens)
            m["tokens"] += int(tokens)
            self.total_tokens += int(tokens)
            self.total_unsplit_tokens += int(tokens)
        if model:
            self._record_model(harness, sid, dt, model, tokens=tokens)
        if cwd:
            dom = anonymize_workspace(cwd)
            if dom:
                self.domains[dom] += 1
        if title:
            red = redact_text(title, max_len=110)
            if is_substantive_topic(red):
                if len(m["topics_by_day"][dt.day]) < 6:
                    if not any(red[:16] in existing for existing in m["topics_by_day"][dt.day]):
                        m["topics_by_day"][dt.day].append(f"[{harness}] {red}")
                if len(self.day_snippets[date_str]) < 4:
                    self.day_snippets[date_str].append(red)

    def add_user_message(
        self,
        harness: str,
        session_id: str,
        dt: Optional[datetime],
        raw_text: str,
        cwd: Optional[str] = None,
    ):
        if not dt or dt.year != self.year:
            return
        if is_automated_user_text(raw_text):
            return
        red = redact_text(raw_text, max_len=150)
        if not red:
            return

        harness = self.resolve_owner(harness, session_id, dt)
        sid = f"{harness}:{session_id}"
        if self._check_cross_harness_dup(harness, sid, dt, red):
            return
        date_str = dt.strftime("%Y-%m-%d")
        self.all_sessions.add(sid)
        self.all_active_days.add(date_str)
        self.total_user_messages += 1

        hs = self.harness_stats[harness]
        hs["sessions"].add(sid)
        hs["user_messages"] += 1
        hs["active_days"].add(date_str)
        hs["active_months"].add(dt.month)

        self.hourly[dt.hour] += 1
        self.weekday[dt.weekday()] += 1
        self.day_counts[date_str] += 1
        self.day_harnesses[date_str][harness] += 1

        m = self.months[dt.month]
        m["sessions"].add(sid)
        m["user_messages"] += 1
        m["daily_counts"][dt.day] += 1
        m["harnesses"][harness] += 1
        m["harness_sessions"][harness].add(sid)

        if cwd:
            dom = anonymize_workspace(cwd)
            if dom:
                self.domains[dom] += 1

        collect_catchphrases(red, self.short_phrases)
        collect_catchphrases(red, m["catchphrases"])
        clean_dir = re.sub(r"\[[^\]]+\]", "", red).strip(" ，。！？!?.,;；:：\"'“”")
        if 3 <= len(clean_dir) <= 24 and not any(ch in clean_dir for ch in "/\\{}[]<>="):
            if re.search(r"[\u4e00-\u9fff]", clean_dir) and clean_dir.lower() not in TRIVIAL_TOPIC_STRINGS:
                self.repeated_directives[clean_dir] += 1
        if 10 <= len(clean_dir) <= 68 and len(self.style_samples) < 48:
            if not any(clean_dir[:10] in s for s in self.style_samples[-8:]):
                if len(self.all_sessions) % 3 == 0 or len(self.style_samples) < 12:
                    self.style_samples.append(clean_dir)

        # Track per-session marathon stats (turns, time span, opening & mid-session hint)
        tr = self.session_traces.get(sid)
        if tr is None:
            tr = {"harness": harness, "first_dt": dt, "last_dt": dt, "turns": 0, "opening": "", "mid": ""}
            self.session_traces[sid] = tr
        tr["turns"] += 1
        if dt < tr["first_dt"]:
            tr["first_dt"] = dt
        if dt > tr["last_dt"]:
            tr["last_dt"] = dt
        if not tr["opening"] and is_substantive_topic(red):
            tr["opening"] = red[:88]
        elif tr["turns"] == 12 and not tr["mid"] and is_substantive_topic(red):
            tr["mid"] = red[:88]

        # Track prompt style & length evolution + shortest/longest extremes
        # Strip XML wrapper noise & fenced code blocks BEFORE measuring authored character length (no 150-char clamp!)
        cleaned_raw = RE_XML_NOISE.sub(" ", raw_text or "")
        cleaned_raw = RE_SELF_CLOSING_XML.sub(" ", cleaned_raw)
        cleaned_raw = RE_USER_REQ_WRAP.sub(" ", cleaned_raw)
        cleaned_raw = RE_CODE_BLOCK.sub(" ", cleaned_raw)
        true_len = len(re.sub(r"\s+", " ", cleaned_raw).strip())
        if true_len == 0:
            true_len = len(clean_dir) if clean_dir else len(red)
        # Exclude >2000-char bulk paste dumps (logs/transcripts) from human typing average so one paste never skews the mean
        if true_len <= 2000:
            self.authored_lens.append(true_len)
            self.msg_len_by_month[dt.month][0] += true_len
            self.msg_len_by_month[dt.month][1] += 1
        else:
            self.pasted_dump_msgs += 1
        if true_len <= 12:
            self.short_cmd_msgs += 1
        elif true_len >= 80:
            self.long_brief_msgs += 1
        else:
            self.mid_dialog_msgs += 1
        if 1 <= len(clean_dir) <= 4 and not any(ch in clean_dir for ch in "/\\{}[]<>="):
            if re.search(r"[\u4e00-\u9fffA-Za-z？?]", clean_dir):
                self.shortest_prompts[clean_dir] += 1
        if 60 <= true_len <= 4000 and is_substantive_topic(red):
            if self.longest_prompt is None or true_len > self.longest_prompt[0]:
                self.longest_prompt = (true_len, date_str, harness, red[:80])
        if RE_QUESTION.search(clean_dir or red):
            self.question_msgs += 1

        # Track tone signals (praise vs pushback vs greenlight)
        tone_target = clean_dir or red
        if RE_TONE_GREENLIGHT.match(tone_target):
            self.tone_counts["greenlight"] += 1
        if RE_TONE_PRAISE.search(tone_target):
            self.tone_counts["praise"] += 1
            if 5 <= len(tone_target) <= 52 and len(self.tone_samples["praise"]) < 6:
                if not any(tone_target[:8] in s for s in self.tone_samples["praise"]):
                    self.tone_samples["praise"].append(tone_target)
        if RE_TONE_PUSHBACK.search(tone_target):
            self.tone_counts["pushback"] += 1
            if 5 <= len(tone_target) <= 52 and len(self.tone_samples["pushback"]) < 6:
                if not any(tone_target[:8] in s for s in self.tone_samples["pushback"]):
                    self.tone_samples["pushback"].append(tone_target)

        # Track offbeat / non-work contrast samples (bucketed by month so one project never crowds out the year)
        if 8 <= len(clean_dir) <= 76 and is_substantive_topic(red) and not RE_WORK_TECH.search(red):
            if RE_OFFBEAT_FUN.search(red):
                bucket = self.offbeat_priority[dt.month]
                if len(bucket) < 4 and not any(clean_dir[:10] in t[2] for t in bucket):
                    bucket.append((date_str, harness, clean_dir[:76]))
            else:
                bucket = self.offbeat_general[dt.month]
                if len(bucket) < 3 and not any(clean_dir[:10] in t[2] for t in bucket):
                    bucket.append((date_str, harness, clean_dir[:76]))

        if is_substantive_topic(red):
            if len(m["topics_by_day"][dt.day]) < 8:
                if not any(red[:16] in existing for existing in m["topics_by_day"][dt.day]):
                    m["topics_by_day"][dt.day].append(f"[{harness}] {red}")
            if len(self.day_snippets[date_str]) < 4:
                if not any(red[:16] in existing for existing in self.day_snippets[date_str]):
                    self.day_snippets[date_str].append(red)
            if dt.month <= 4 and len(self.early_prompts) < 12:
                self.early_prompts.append((date_str, harness, red[:100]))
            elif dt.month >= 11 and len(self.late_prompts) < 12:
                self.late_prompts.append((date_str, harness, red[:100]))

        # Late night detection: 00:00 - 04:59
        if 0 <= dt.hour < 5:
            m["night_sessions"].add(sid)
            self.night_total_count += 1
            mins = dt.hour * 60 + dt.minute
            ev = (mins, dt.strftime("%Y-%m-%d %H:%M"), harness, red[:80])
            if len(m["night_events"]) < 50:
                m["night_events"].append(ev)
            if len(self.night_events) < 200 or mins > self.night_events[-1][0]:
                self.night_events.append(ev)
                if len(self.night_events) > 250:
                    self.night_events.sort(key=lambda x: x[0], reverse=True)
                    del self.night_events[200:]

    def add_assistant_message(
        self,
        harness: str,
        session_id: str,
        dt: Optional[datetime],
        model: Optional[str] = None,
        tokens: int = 0,
        input_tokens: int = 0,
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
        output_tokens: int = 0,
        tool_calls: Optional[List[str]] = None,
    ):
        if not dt or dt.year != self.year:
            return
        harness = self.resolve_owner(harness, session_id, dt)
        sid = f"{harness}:{session_id}"
        if self._is_dup_session_covered(sid, dt, check_assistant=True):
            return
        self.canonical_has_assistant.add(sid)
        prev_dt = self.canonical_last_dt.get(sid)
        if prev_dt is None or dt > prev_dt:
            self.canonical_last_dt[sid] = dt
        self.total_assistant_messages += 1
        hs = self.harness_stats[harness]
        hs["assistant_messages"] += 1
        hs["active_months"].add(dt.month)
        m = self.months[dt.month]
        m["assistant_messages"] += 1
        split_sum = int(input_tokens or 0) + int(cache_read_tokens or 0) + int(cache_write_tokens or 0) + int(output_tokens or 0)
        eff_tokens = int(tokens or 0) if int(tokens or 0) > 0 else split_sum
        if eff_tokens > 0:
            hs["tokens"] += eff_tokens
            m["tokens"] += eff_tokens
            self.total_tokens += eff_tokens
            if split_sum > 0:
                self.total_input_tokens += int(input_tokens or 0)
                self.total_cache_read_tokens += int(cache_read_tokens or 0)
                self.total_cache_write_tokens += int(cache_write_tokens or 0)
                self.total_output_tokens += int(output_tokens or 0)
                m["output_tokens"] += int(output_tokens or 0)
                m["cache_read_tokens"] += int(cache_read_tokens or 0)
                if eff_tokens > split_sum:
                    self.total_unsplit_tokens += (eff_tokens - split_sum)
            else:
                self.total_unsplit_tokens += eff_tokens
        if model:
            self._record_model(harness, sid, dt, model, tokens=eff_tokens)
        if tool_calls:
            for tc in tool_calls:
                if tc:
                    s_tc = str(tc)
                    self.action_tools[s_tc] += 1
                    bucket = classify_action_tool(s_tc)
                    if bucket:
                        self.action_buckets[bucket] += 1

    def to_digest(self) -> Dict[str, Any]:
        sorted_days = sorted(self.all_active_days)
        longest_streak = 0
        streak_range = None
        cur_streak = 0
        cur_start = None
        prev_dt = None
        for ds in sorted_days:
            d = datetime.strptime(ds, "%Y-%m-%d").date()
            if prev_dt and (d - prev_dt).days == 1:
                cur_streak += 1
            else:
                cur_streak = 1
                cur_start = ds
            if cur_streak > longest_streak:
                longest_streak = cur_streak
                streak_range = [cur_start, ds]
            prev_dt = d

        busiest_day = None
        if self.day_counts:
            b_date, b_cnt = self.day_counts.most_common(1)[0]
            busiest_day = {
                "date": b_date,
                "user_messages": b_cnt,
                "harnesses": dict(self.day_harnesses[b_date].most_common(5)),
                "sample_topics": self.day_snippets[b_date][:4],
            }

        latest_night = None
        if self.night_events:
            self.night_events.sort(key=lambda x: x[0], reverse=True)
            _, ts_str, n_tool, n_snip = self.night_events[0]
            latest_night = {
                "datetime": ts_str,
                "harness": n_tool,
                "topic_hint": n_snip,
                "total_late_night_messages": self.night_total_count,
            }

        peak_hour = self.hourly.most_common(1)[0][0] if self.hourly else None

        # Harnesses breakdown
        harnesses_summary = []
        for hid, st in sorted(
            self.harness_stats.items(),
            key=lambda kv: (kv[1]["user_messages"] + len(kv[1]["sessions"]) * 5),
            reverse=True,
        ):
            if not st["sessions"] and st["user_messages"] == 0:
                continue
            harnesses_summary.append(
                {
                    "id": hid,
                    "label": HARNESS_LABELS.get(hid, hid),
                    "sessions": len(st["sessions"]),
                    "user_messages": st["user_messages"],
                    "assistant_messages": st["assistant_messages"],
                    "tokens": st["tokens"],
                    "active_days": len(st["active_days"]),
                    "active_months": sorted(st["active_months"]),
                    "top_models": [k for k, _ in st["models"].most_common(4)],
                }
            )

        # Models breakdown (distinct from Harnesses!)
        models_summary = []
        for mname, ms in sorted(
            self.model_stats.items(),
            key=lambda kv: (len(kv[1]["sessions"]) * 10 + kv[1]["turns"]),
            reverse=True,
        ):
            models_summary.append(
                {
                    "name": mname,
                    "vendor": ms["vendor"],
                    "sessions": len(ms["sessions"]),
                    "turns": ms["turns"],
                    "tokens": ms["tokens"],
                    "active_months": sorted(ms["active_months"]),
                    "harnesses": [HARNESS_LABELS.get(h, h) for h, _ in ms["harnesses"].most_common(4)],
                    "variants": [k for k, _ in ms["raw_variants"].most_common(4)],
                }
            )

        # Weekend ratio
        wkday_msgs = sum(self.weekday.get(i, 0) for i in range(5))
        wkend_msgs = sum(self.weekday.get(i, 0) for i in (5, 6))
        total_wk = wkday_msgs + wkend_msgs
        weekend_pct = round(wkend_msgs / total_wk * 100, 1) if total_wk > 0 else 0.0

        # Monthly digests
        months_out = []
        for m_num in range(1, 13):
            m = self.months[m_num]
            days_in_month = calendar.monthrange(self.year, m_num)[1]
            sampled_topics = sample_month_topics(m["topics_by_day"], limit=30)
            peak_d = m["daily_counts"].most_common(1)[0] if m["daily_counts"] else None
            m_latest_night = None
            if m["night_events"]:
                m["night_events"].sort(key=lambda x: x[0], reverse=True)
                _, n_ts, n_h, n_txt = m["night_events"][0]
                m_latest_night = {"datetime": n_ts, "harness": n_h, "topic_hint": n_txt}
            # Combine harness session & message activity for month ranking
            m_harnesses = []
            for h_id in set(list(m["harnesses"].keys()) + list(m["harness_sessions"].keys())):
                m_harnesses.append(
                    {
                        "id": h_id,
                        "label": HARNESS_LABELS.get(h_id, h_id),
                        "sessions": len(m["harness_sessions"][h_id]),
                        "messages": m["harnesses"].get(h_id, 0),
                    }
                )
            m_harnesses.sort(key=lambda x: (x["messages"] + x["sessions"] * 5), reverse=True)

            months_out.append(
                {
                    "month": m_num,
                    "days_in_month": days_in_month,
                    "first_weekday": calendar.monthrange(self.year, m_num)[0],
                    "sessions": len(m["sessions"]),
                    "user_messages": m["user_messages"],
                    "assistant_messages": m["assistant_messages"],
                    "tokens": m["tokens"],
                    "output_tokens": m["output_tokens"],
                    "cache_read_tokens": m["cache_read_tokens"],
                    "active_days": len(m["daily_counts"]),
                    "night_sessions": len(m["night_sessions"]),
                    "peak_day": {"day": peak_d[0], "messages": peak_d[1]} if peak_d else None,
                    "latest_night": m_latest_night,
                    "daily_counts": {str(d): c for d, c in sorted(m["daily_counts"].items())},
                    "harnesses": m_harnesses[:6],
                    "top_models": [{"name": k, "vendor": classify_model_vendor(k), "turns": v} for k, v in m["models"].most_common(5)],
                    "model_mix": [
                        {"name": k, "vendor": classify_model_vendor(k), "sessions": len(m["model_sessions"][k]), "turns": v}
                        for k, v in m["models"].most_common(12)
                    ],
                    "top_catchphrases": [{"phrase": k, "count": v} for k, v in m["catchphrases"].most_common(5)],
                    "sample_topics": sampled_topics,
                }
            )

        # Token tier & breakdown
        split_prompt_total = self.total_input_tokens + self.total_cache_write_tokens + self.total_cache_read_tokens
        cache_hit_pct = round(self.total_cache_read_tokens / split_prompt_total * 100, 1) if split_prompt_total > 0 else 0.0
        tt = self.total_tokens
        if tt >= 100_000_000_000:
            tier_zh, tier_en = "千亿 Token 殿堂", "100B+ HALL OF FAME"
        elif tt >= 10_000_000_000:
            tier_zh, tier_en = "百亿 Token 俱乐部", "10B+ BILLION CLUB"
        elif tt >= 1_000_000_000:
            tier_zh, tier_en = "十亿 Token 主力", "1B+ POWER CREATOR"
        elif tt >= 100_000_000:
            tier_zh, tier_en = "亿级共创者", "100M+ CO-CREATOR"
        elif tt >= 10_000_000:
            tier_zh, tier_en = "千万级手账人", "10M+ CHRONICLER"
        elif tt >= 1_000_000:
            tier_zh, tier_en = "百万字共创者", "1M+ CO-CREATOR"
        else:
            tier_zh, tier_en = "AI 灵感共创者", "AI CO-CREATOR"

        # Human-resonance signal summaries (deduped by opening prefix so forked sessions don't repeat)
        marathons = []
        seen_openings = set()
        for tr in sorted(self.session_traces.values(), key=lambda x: x["turns"], reverse=True):
            if tr["turns"] < 8 or not tr["opening"]:
                continue
            op_key = tr["opening"][:18]
            if op_key in seen_openings:
                continue
            seen_openings.add(op_key)
            span_min = max(1, int((tr["last_dt"] - tr["first_dt"]).total_seconds() // 60))
            item = {
                "date": tr["first_dt"].strftime("%Y-%m-%d"),
                "harness": HARNESS_LABELS.get(tr["harness"], tr["harness"]),
                "user_turns": tr["turns"],
                "span_hours": round(span_min / 60, 1),
                "opening": tr["opening"],
            }
            if tr["mid"] and tr["mid"] != tr["opening"]:
                item["mid_hint"] = tr["mid"]
            marathons.append(item)
            if len(marathons) >= 4:
                break

        # Distinct-day late-night snapshots (00:00 - 04:59)
        late_night_samples = []
        seen_ln_days = set()
        for mins, ts_str, n_tool, n_snip in sorted(self.night_events, key=lambda x: (x[0], len(x[3])), reverse=True):
            day_key = ts_str[:10]
            if day_key in seen_ln_days or len(n_snip.strip()) < 6:
                continue
            seen_ln_days.add(day_key)
            late_night_samples.append({
                "datetime": ts_str,
                "harness": HARNESS_LABELS.get(n_tool, n_tool),
                "text": n_snip,
            })
            if len(late_night_samples) >= 6:
                break

        # Offbeat / contrast samples: round-robin across months so diverse moments across the year surface
        offbeat_picked: List[Tuple[str, str, str]] = []
        for pool in (self.offbeat_priority, self.offbeat_general):
            for idx in range(3):
                for mn in range(1, 13):
                    arr = pool.get(mn) or []
                    if idx < len(arr) and len(offbeat_picked) < 8:
                        offbeat_picked.append(arr[idx])
        offbeat_picked.sort(key=lambda x: x[0])
        offbeat_samples = [
            {"date": d, "harness": HARNESS_LABELS.get(h, h), "text": txt}
            for d, h, txt in offbeat_picked[:8]
        ]

        # Prompt style evolution (untruncated trimmed mean <=2000 chars, median, p90 & bucket share)
        active_m_nums = [mn for mn in range(1, 13) if self.msg_len_by_month[mn][1] >= 5]
        early_ms = active_m_nums[:2]
        late_ms = active_m_nums[-2:] if len(active_m_nums) >= 2 else active_m_nums
        def _avg_len(m_list):
            tot_c = sum(self.msg_len_by_month[x][0] for x in m_list)
            tot_n = sum(self.msg_len_by_month[x][1] for x in m_list)
            return round(tot_c / tot_n, 1) if tot_n > 0 else 0.0
        sorted_lens = sorted(self.authored_lens)
        n_lens = len(sorted_lens)
        median_chars = (
            round((sorted_lens[n_lens // 2 - 1] + sorted_lens[n_lens // 2]) / 2, 1)
            if n_lens > 0 and n_lens % 2 == 0
            else (float(sorted_lens[n_lens // 2]) if n_lens > 0 else 0.0)
        )
        p90_chars = sorted_lens[min(n_lens - 1, int(n_lens * 0.9))] if n_lens > 0 else 0
        tot_u = max(1, self.total_user_messages)
        short_pct = round(self.short_cmd_msgs / tot_u * 100, 1)
        long_pct = round(self.long_brief_msgs / tot_u * 100, 1)
        mid_pct = round(max(0.0, 100.0 - short_pct - long_pct), 1) if self.total_user_messages > 0 else 0.0
        prompt_style = {
            "avg_chars_overall": _avg_len(list(range(1, 13))),
            "median_chars": median_chars,
            "p90_chars": p90_chars,
            "avg_chars_early": _avg_len(early_ms),
            "avg_chars_late": _avg_len(late_ms),
            "early_months": early_ms,
            "late_months": late_ms,
            "question_pct": round(self.question_msgs / tot_u * 100, 1),
            "short_cmd_pct": short_pct,
            "mid_dialog_pct": mid_pct,
            "long_brief_pct": long_pct,
            "sampled_messages": n_lens,
            "pasted_dump_count": self.pasted_dump_msgs,
        }

        tone_signals = {
            "praise_count": self.tone_counts.get("praise", 0),
            "pushback_count": self.tone_counts.get("pushback", 0),
            "greenlight_count": self.tone_counts.get("greenlight", 0),
            "praise_samples": self.tone_samples["praise"][:4],
            "pushback_samples": self.tone_samples["pushback"][:4],
        }

        # Prompt extremes (shortest replies vs longest spec/brief)
        prompt_extremes: Dict[str, Any] = {
            "shortest_top": [
                {"text": k, "count": v}
                for k, v in self.shortest_prompts.most_common(5)
                if v >= 2
            ],
            "longest": {
                "chars": self.longest_prompt[0],
                "date": self.longest_prompt[1],
                "harness": HARNESS_LABELS.get(self.longest_prompt[2], self.longest_prompt[2]),
                "preview": self.longest_prompt[3],
            } if self.longest_prompt else None,
        }

        # Harness migration & multi-tool juggling days
        monthly_leaders = []
        switches = []
        prev_lead = None
        for mo in months_out:
            if mo["user_messages"] < 5 or not mo["harnesses"]:
                continue
            top_h = mo["harnesses"][0]
            tot_m = sum(h["messages"] for h in mo["harnesses"]) or 1
            share = round(top_h["messages"] / tot_m * 100, 1)
            monthly_leaders.append({"month": mo["month"], "harness": top_h["label"], "share_pct": share})
            if prev_lead and prev_lead["harness"] != top_h["label"]:
                switches.append({
                    "from_month": prev_lead["month"],
                    "from": prev_lead["harness"],
                    "to_month": mo["month"],
                    "to": top_h["label"],
                })
            prev_lead = {"month": mo["month"], "harness": top_h["label"]}
        multi_days = [(d, hs) for d, hs in self.day_harnesses.items() if len(hs) >= 2]
        peak_multi = max(multi_days, key=lambda x: (len(x[1]), sum(x[1].values()))) if multi_days else None
        harness_migration = {
            "monthly_leaders": monthly_leaders,
            "switches": switches[:4],
            "multi_tool_days": len(multi_days),
            "peak_multi_tool_day": {
                "date": peak_multi[0],
                "harnesses": [HARNESS_LABELS.get(h, h) for h, _ in peak_multi[1].most_common(5)],
                "messages": sum(peak_multi[1].values()),
            } if peak_multi else None,
        }

        # Model migration: monthly leading vendor, switches, and same-day multi-vendor juggling
        mv_days = [(d, vs) for d, vs in self.day_vendors.items() if len(vs) >= 2]
        peak_mv = max(mv_days, key=lambda x: (len(x[1]), self.day_counts.get(x[0], 0))) if mv_days else None
        model_migration = derive_model_migration(
            months_out,
            models_summary,
            multi_vendor_days=len(mv_days),
            peak_multi_vendor_day={"date": peak_mv[0], "vendors": sorted(peak_mv[1])} if peak_mv else None,
        )

        # Holiday & deep-night (02:00-04:59) check-ins
        fixed_holidays = {
            f"{self.year}-01-01": "元旦",
            f"{self.year}-02-14": "情人节",
            f"{self.year}-05-01": "劳动节",
            f"{self.year}-10-01": "国庆节",
            f"{self.year}-12-25": "圣诞节",
            f"{self.year}-12-31": "跨年夜",
        }
        lunar_holidays = {
            2025: {"2025-01-28": "除夕", "2025-01-29": "大年初一"},
            2026: {"2026-02-16": "除夕", "2026-02-17": "大年初一"},
            2027: {"2027-02-05": "除夕", "2027-02-06": "大年初一"},
        }
        fixed_holidays.update(lunar_holidays.get(self.year, {}))
        holiday_list = []
        for hdate, hname in sorted(fixed_holidays.items()):
            cnt = self.day_counts.get(hdate, 0)
            if cnt > 0:
                holiday_list.append({
                    "date": hdate,
                    "holiday": hname,
                    "messages": cnt,
                    "hint": (self.day_snippets.get(hdate) or [""])[0][:60],
                })
        deep_night_days = len({ts[:10] for mins, ts, _, _ in self.night_events if mins >= 120})
        holiday_hits = {
            "holidays_active": holiday_list,
            "deep_night_02_05_days": deep_night_days,
        }

        untracked_harnesses = [
            h["label"] for h in harnesses_summary
            if h["tokens"] == 0 and (h["sessions"] >= 5 or h["user_messages"] >= 10)
        ]
        peak_token_month = max(months_out, key=lambda x: x["tokens"]) if months_out else None

        weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        return {
            "schema_version": "3.0",
            "year": self.year,
            "scanned_at": datetime.now(LOCAL_TZ).isoformat(timespec="seconds"),
            "privacy_redacted": True,
            "overview": {
                "total_sessions": len(self.all_sessions),
                "total_user_messages": self.total_user_messages,
                "total_assistant_messages": self.total_assistant_messages,
                "total_tokens": self.total_tokens,
                "token_breakdown": {
                    "total_tokens": self.total_tokens,
                    "input_tokens": self.total_input_tokens,
                    "cache_write_tokens": self.total_cache_write_tokens,
                    "cache_read_tokens": self.total_cache_read_tokens,
                    "output_tokens": self.total_output_tokens,
                    "unsplit_tokens": self.total_unsplit_tokens,
                    "cache_hit_pct": cache_hit_pct,
                    "tier_badge": tier_zh,
                    "tier_en": tier_en,
                    "peak_month": {
                        "month": peak_token_month["month"],
                        "tokens": peak_token_month["tokens"],
                    } if peak_token_month and peak_token_month["tokens"] > 0 else None,
                    "untracked_harnesses": untracked_harnesses,
                },
                "total_active_days": len(self.all_active_days),
                "first_active_day": sorted_days[0] if sorted_days else None,
                "last_active_day": sorted_days[-1] if sorted_days else None,
                "longest_streak_days": longest_streak,
                "longest_streak_range": streak_range,
                "peak_hour": peak_hour,
                "weekend_share_pct": weekend_pct,
                "hourly_distribution": {str(h): self.hourly.get(h, 0) for h in range(24)},
                "weekday_distribution": {weekday_names[i]: self.weekday.get(i, 0) for i in range(7)},
                "busiest_day": busiest_day,
                "latest_night": latest_night,
                "harnesses_detected": list(self.harnesses_detected.values()),
                "harnesses_breakdown": harnesses_summary,
                "models_breakdown": models_summary[:20],
                "action_stats": {
                    "shell_commands": self.action_buckets.get("shell_commands", 0),
                    "file_reads": self.action_buckets.get("file_reads", 0),
                    "file_edits": self.action_buckets.get("file_edits", 0),
                    "web_actions": self.action_buckets.get("web_actions", 0),
                    "top_tools": [{"name": k, "count": v} for k, v in self.action_tools.most_common(10)],
                },
                "top_domains": [{"domain": k, "count": v} for k, v in self.domains.most_common(8)],
                "top_skills": [
                    {"skill": k, "sessions": len(v)}
                    for k, v in sorted(self.skill_sessions.items(), key=lambda kv: len(kv[1]), reverse=True)[:18]
                ],
                "top_catchphrases": [{"phrase": k, "count": v} for k, v in self.short_phrases.most_common(12)],
                "repeated_directives": [
                    {"text": k, "count": v}
                    for k, v in self.repeated_directives.most_common(24)
                    if v >= 2
                ],
                "communication_samples": self.style_samples[:36],
                "early_prompts_sample": [{"date": d, "harness": h, "text": t} for d, h, t in self.early_prompts[:6]],
                "late_prompts_sample": [{"date": d, "harness": h, "text": t} for d, h, t in self.late_prompts[:6]],
                "marathon_sessions": marathons,
                "tone_signals": tone_signals,
                "offbeat_samples": offbeat_samples,
                "late_night_samples": late_night_samples,
                "prompt_style": prompt_style,
                "prompt_extremes": prompt_extremes,
                "harness_migration": harness_migration,
                "model_migration": model_migration,
                "holiday_hits": holiday_hits,
                "dedup_summary": {
                    "enabled": self.dedup_stats["enabled"],
                    "owner_policy": self.dedup_stats["owner_policy"],
                    "wrapper_sdk_merged": self.dedup_stats["wrapper_sdk_merged"],
                    "wrapper_internal_deduped": self.dedup_stats["wrapper_internal_deduped"],
                    "cross_harness_sessions_deduped": self.dedup_stats["cross_harness_sessions_deduped"],
                    "cross_harness_msgs_skipped": self.dedup_stats["cross_harness_msgs_skipped"],
                    "pairs": dict(self.dedup_stats["pairs"].most_common(12)),
                },
            },
            "months": months_out,
        }


# ---------------------------------------------------------------------------
# Harness Adapters (Full Multi-Tool Roster)
# ---------------------------------------------------------------------------

def scan_claude_code(agg: Aggregator, home: Path):
    base = home / ".claude"
    if not base.exists():
        return
    project_files = glob.glob(str(base / "projects" / "*" / "*.jsonl"))
    subagent_files = glob.glob(str(base / "projects" / "*" / "*" / "subagents" / "*.jsonl"))
    hist_file = base / "history.jsonl"
    sources = len(project_files) + len(subagent_files) + (1 if hist_file.exists() else 0)
    if sources == 0:
        return
    agg.mark_harness_detected("claude-code", sources)

    # Sort oldest-first so original sessions claim canonical message/user IDs before any forked copies
    try:
        project_files.sort(key=lambda p: os.path.getmtime(p))
    except OSError:
        pass

    seen_sessions = set()
    seen_user_uuids: set = set()
    # Cross-file global dedup by Anthropic message.id prevents forked/rewound Claude Code sessions from double-counting
    # AND cleanly merges subagent assistant turns without duplicating shared messages.
    global_asst_by_id: Dict[str, Tuple[str, datetime, Optional[str], int, int, int, int, int, List[str]]] = {}
    year_str = f'"{agg.year}-'

    def _record_asst(target_sid: str, obj: Dict[str, Any], msg: Dict[str, Any], dt: datetime):
        raw_mid = msg.get("id")
        mid = str(raw_mid) if raw_mid else f"{target_sid}:{obj.get('uuid') or id(obj)}"
        model = msg.get("model")
        usage = msg.get("usage") if isinstance(msg.get("usage"), dict) else {}
        in_t = int(usage.get("input_tokens", 0) or 0)
        out_t = int(usage.get("output_tokens", 0) or 0)
        cr_t = int(usage.get("cache_read_input_tokens", 0) or 0)
        cw_t = int(usage.get("cache_creation_input_tokens", 0) or 0)
        tokens = in_t + out_t + cr_t + cw_t
        tcs = []
        content = msg.get("content")
        if isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name"):
                    tcs.append(b["name"])
        prev = global_asst_by_id.get(mid)
        if prev is None:
            global_asst_by_id[mid] = (target_sid, dt, model, tokens, in_t, cr_t, cw_t, out_t, tcs)
        else:
            p_sid, p_dt, p_mod, p_tok, p_in, p_cr, p_cw, p_out, p_tcs = prev
            # Same-session streaming chunks accumulate tool_calls & take max tokens; cross-file forks skip duplicating tool_calls
            merged_tcs = (p_tcs + tcs) if p_sid == target_sid else p_tcs
            if tokens > p_tok:
                global_asst_by_id[mid] = (p_sid, p_dt, model or p_mod, tokens, in_t, cr_t, cw_t, out_t, merged_tcs)
            else:
                global_asst_by_id[mid] = (p_sid, p_dt, model or p_mod, p_tok, p_in, p_cr, p_cw, p_out, merged_tcs)

    for fp in project_files:
        try:
            if datetime.fromtimestamp(os.path.getmtime(fp)).year < agg.year:
                continue
        except OSError:
            continue

        sid = Path(fp).stem
        seen_sessions.add(sid)
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if "SKILL.md" in line and year_str in line:
                        for sk in RE_SKILL_MD.findall(line):
                            agg.add_skill_use("claude-code", sid, sk)
                    if '"Skill"' in line and year_str in line:
                        for sk in RE_SKILL_TOOL.findall(line):
                            agg.add_skill_use("claude-code", sid, sk)
                    if "<command-name>" in line and year_str in line:
                        for sk in RE_SLASH_CMD.findall(line):
                            agg.add_skill_use("claude-code", sid, sk)
                    is_user = '"type":"user"' in line or '"type": "user"' in line
                    is_asst = not is_user and ('"type":"assistant"' in line or '"type": "assistant"' in line)
                    if not is_user and not is_asst:
                        continue
                    if year_str not in line:
                        continue
                    if is_user and ('"type":"tool_result"' in line or '"type": "tool_result"' in line):
                        continue
                    if len(line) > 300_000 and is_user:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    etype = obj.get("type")
                    if etype not in ("user", "assistant"):
                        continue
                    if obj.get("isSidechain") or obj.get("isMeta"):
                        continue
                    dt = parse_ts(obj.get("timestamp") or obj.get("sentAtMs"))
                    if not dt or dt.year != agg.year:
                        continue
                    msg = obj.get("message")
                    if not isinstance(msg, dict):
                        continue

                    if etype == "user":
                        if obj.get("turnOrigin") in AUTOMATED_TURN_ORIGINS:
                            continue
                        if obj.get("promptSource") in AUTOMATED_PROMPT_SOURCES:
                            continue
                        uid = obj.get("uuid")
                        if uid:
                            if uid in seen_user_uuids:
                                continue
                            seen_user_uuids.add(uid)
                        content = msg.get("content")
                        if isinstance(content, list) and content and all(
                            isinstance(b, dict) and b.get("type") == "tool_result" for b in content
                        ):
                            continue
                        txt = extract_text_from_content(content)
                        if txt.strip():
                            agg.add_user_message("claude-code", sid, dt, txt, cwd=obj.get("cwd"))
                    elif etype == "assistant":
                        _record_asst(sid, obj, msg, dt)
        except OSError:
            continue

    # Subagent transcripts: capture real assistant token burn, model, tool_calls & skills under parent session
    # (never count subagent prompts as human user messages or inflate session counts).
    for sfp in subagent_files:
        try:
            if datetime.fromtimestamp(os.path.getmtime(sfp)).year < agg.year:
                continue
        except OSError:
            continue
        parent_sid = Path(sfp).parents[1].name
        try:
            with open(sfp, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if "SKILL.md" in line and year_str in line:
                        for sk in RE_SKILL_MD.findall(line):
                            agg.add_skill_use("claude-code", parent_sid, sk)
                    if '"Skill"' in line and year_str in line:
                        for sk in RE_SKILL_TOOL.findall(line):
                            agg.add_skill_use("claude-code", parent_sid, sk)
                    if '"type":"assistant"' not in line and '"type": "assistant"' not in line:
                        continue
                    if year_str not in line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if obj.get("type") != "assistant" or obj.get("isMeta"):
                        continue
                    dt = parse_ts(obj.get("timestamp") or obj.get("sentAtMs"))
                    if not dt or dt.year != agg.year:
                        continue
                    msg = obj.get("message")
                    if isinstance(msg, dict):
                        _record_asst(parent_sid, obj, msg, dt)
        except OSError:
            continue

    for target_sid, dt, model, tokens, in_t, cr_t, cw_t, out_t, tcs in global_asst_by_id.values():
        agg.add_assistant_message(
            "claude-code", target_sid, dt, model=model, tokens=tokens,
            input_tokens=in_t, cache_read_tokens=cr_t, cache_write_tokens=cw_t, output_tokens=out_t,
            tool_calls=tcs,
        )

    if hist_file.exists():
        try:
            with open(hist_file, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    sid = str(obj.get("sessionId") or "hist")
                    if sid in seen_sessions:
                        continue
                    dt = parse_ts(obj.get("timestamp"))
                    txt = str(obj.get("display") or "")
                    if dt and txt:
                        agg.add_user_message("claude-code", sid, dt, txt, cwd=obj.get("project"))
        except OSError:
            pass


def scan_claude_desktop(agg: Aggregator, home: Path):
    files = []
    for d in get_app_support_dirs(home, "Claude"):
        files.extend(glob.glob(str(d / "claude-code-sessions" / "**" / "local_*.json"), recursive=True))
    if not files:
        return
    agg.mark_harness_detected("claude-desktop", len(files))
    for fp in files:
        try:
            obj = json.loads(Path(fp).read_text(encoding="utf-8", errors="ignore"))
            if not isinstance(obj, dict):
                continue
            dt = parse_ts(obj.get("createdAt") or obj.get("lastActivityAt"))
            if not dt or dt.year != agg.year:
                continue
            sid = str(obj.get("sessionId") or Path(fp).stem)
            agg.add_session_meta(
                "claude-desktop",
                sid,
                dt,
                model=obj.get("model"),
                cwd=obj.get("cwd") or obj.get("originCwd"),
                title=obj.get("title"),
            )
            if obj.get("title"):
                agg.add_user_message("claude-desktop", sid, dt, str(obj["title"]), cwd=obj.get("cwd"))
        except Exception:
            continue


def _read_codex_rollout_bytes(fp: str, zstd_bin: Optional[str]) -> Optional[bytes]:
    if fp.endswith(".zst"):
        try:
            import compression.zstd as _cz  # Python 3.14+ stdlib
            with open(fp, "rb") as f:
                return _cz.decompress(f.read())
        except Exception:
            pass
        try:
            import zstandard as _zs  # optional third-party
            with open(fp, "rb") as f:
                return _zs.ZstdDecompressor().stream_reader(f).read()
        except Exception:
            pass
        if not zstd_bin:
            return None
        try:
            return subprocess.check_output([zstd_bin, "-dc", fp], stderr=subprocess.DEVNULL, timeout=15)
        except Exception:
            return None
    try:
        return Path(fp).read_bytes()
    except OSError:
        return None


def _parse_codex_rollout(fp: str, year_bytes: bytes, zstd_bin: Optional[str]) -> Optional[Dict[str, Any]]:
    raw = _read_codex_rollout_bytes(fp, zstd_bin)
    if not raw:
        return None
    tid = None
    m_uuid = RE_UUID.search(os.path.basename(fp))
    if m_uuid:
        tid = m_uuid.group(0)
    first_tot = first_last = final_tot = None
    last_dt: Optional[datetime] = None
    model: Optional[str] = None
    tools: List[str] = []
    user_msgs: List[Tuple[datetime, str]] = []
    for line in raw.splitlines():
        has_tc = b'"token_count"' in line
        has_fn = b'"function_call"' in line or b'"custom_tool_call"' in line
        has_um = (b'"role":"user"' in line or b'"role": "user"' in line) and year_bytes in line
        has_meta = (tid is None and b'"session_meta"' in line) or (model is None and b'"turn_context"' in line)
        if not (has_tc or has_fn or has_um or has_meta):
            continue
        if has_um and not has_tc and not has_fn and len(line) > 300_000:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        ts_raw = obj.get("timestamp")
        p = obj.get("payload")
        if not isinstance(p, dict):
            continue
        if has_meta:
            if obj.get("type") == "session_meta" and p.get("id"):
                tid = str(p["id"])
            elif obj.get("type") == "turn_context" and p.get("model"):
                model = str(p["model"])
        if has_fn and p.get("name") and len(tools) < 80:
            if year_bytes in line:
                tools.append(str(p["name"]))
        if has_um and obj.get("type") == "response_item" and p.get("type") == "message" and p.get("role") == "user":
            u_dt = parse_ts(ts_raw)
            if u_dt:
                txt = extract_text_from_content(p.get("content"))
                if txt and not is_automated_user_text(txt):
                    user_msgs.append((u_dt, txt))
        if has_tc:
            info = p.get("info")
            if isinstance(info, dict):
                tu = info.get("total_token_usage")
                lu = info.get("last_token_usage")
                if isinstance(tu, dict):
                    if first_tot is None:
                        first_tot = tu
                        first_last = lu if isinstance(lu, dict) else {}
                    final_tot = tu
                    dt = parse_ts(ts_raw)
                    if dt:
                        last_dt = dt
    if not tid:
        tid = Path(fp).stem
    net = None
    if final_tot:
        # Codex thread_spawn / forked subagents copy parent's cumulative total_token_usage as starting baseline.
        # Strip any inherited baseline when first_total substantially exceeds first_last.
        base_in = base_cr = base_cw = base_out = 0
        if first_tot and first_last:
            ft = int(first_tot.get("total_tokens") or 0)
            lt = int(first_last.get("total_tokens") or 0)
            if lt > 0 and ft > lt * 1.05:
                base_in = max(0, int(first_tot.get("input_tokens") or 0) - int(first_last.get("input_tokens") or 0))
                base_cr = max(0, int(first_tot.get("cached_input_tokens") or 0) - int(first_last.get("cached_input_tokens") or 0))
                base_cw = max(0, int(first_tot.get("cache_write_input_tokens") or 0) - int(first_last.get("cache_write_input_tokens") or 0))
                base_out = max(0, int(first_tot.get("output_tokens") or 0) - int(first_last.get("output_tokens") or 0))
        net_in_all = max(0, int(final_tot.get("input_tokens") or 0) - base_in)
        net_cr = max(0, int(final_tot.get("cached_input_tokens") or 0) - base_cr)
        net_cw = max(0, int(final_tot.get("cache_write_input_tokens") or 0) - base_cw)
        net_out = max(0, int(final_tot.get("output_tokens") or 0) - base_out)
        # OpenAI input_tokens includes cached_input_tokens; subtract cached to avoid double counting
        net_fresh = max(0, net_in_all - net_cr - net_cw)
        net_tot = net_fresh + net_cr + net_cw + net_out
        if net_tot > 0:
            net = (net_tot, net_fresh, net_cr, net_cw, net_out)
    return {"tid": tid, "net": net, "dt": last_dt, "model": model, "tools": tools, "user_msgs": user_msgs}


def scan_codex(agg: Aggregator, home: Path):
    base = home / ".codex"
    if not base.exists():
        return
    state_dbs = sorted(glob.glob(str(base / "state*.sqlite")), key=os.path.getmtime, reverse=True)
    hist_file = base / "history.jsonl"
    rollout_files = []
    for sub in ("sessions", "archived_sessions"):
        sub_dir = base / sub
        if sub_dir.exists():
            for root, _, files in os.walk(sub_dir):
                for fn in files:
                    if fn.endswith(".jsonl") or fn.endswith(".jsonl.zst"):
                        rollout_files.append(os.path.join(root, fn))

    sources = len(state_dbs) + (1 if hist_file.exists() else 0) + len(rollout_files)
    if sources == 0:
        return
    agg.mark_harness_detected("codex", sources)

    # Check Codex external_agent_session_imports.json to avoid double-counting sessions imported from Claude Code / etc.
    imported_skip_tids: set = set()
    imp_file = base / "external_agent_session_imports.json"
    if agg.dedup_enabled and imp_file.exists():
        try:
            imp_obj = json.loads(imp_file.read_text(encoding="utf-8", errors="ignore"))
            recs = imp_obj.get("records") if isinstance(imp_obj, dict) else (imp_obj if isinstance(imp_obj, list) else [])
            for r in recs or []:
                if not isinstance(r, dict):
                    continue
                tid = str(r.get("imported_thread_id") or "").strip()
                sp = str(r.get("source_path") or "")
                if not tid or not sp:
                    continue
                src_sid = Path(sp).stem
                if (".claude" in sp and ("claude-code", src_sid) in agg.ingested_native_sids) or os.path.exists(sp):
                    imported_skip_tids.add(tid)
                    agg.dedup_stats["cross_harness_sessions_deduped"] += 1
                    agg.dedup_stats["pairs"]["codex ~= claude-code (external_import)"] += 1
        except Exception:
            pass

    # Parse rollout JSONL / JSONL.ZST files in parallel to recover full read/write token splits & strip subagent baselines
    zstd_bin = shutil.which("zstd")
    year_bytes = f'"{agg.year}-'.encode("ascii")
    rollout_by_tid: Dict[str, Dict[str, Any]] = {}
    if rollout_files:
        readable = [fp for fp in rollout_files if not fp.endswith(".zst") or zstd_bin is not None]
        if not readable and rollout_files:
            # Try Python 3.14 stdlib / zstandard even without CLI binary
            readable = rollout_files
        if readable:
            with ThreadPoolExecutor(max_workers=6) as ex:
                for res in ex.map(lambda p: _parse_codex_rollout(p, year_bytes, zstd_bin), readable):
                    if res and res.get("tid"):
                        rollout_by_tid[res["tid"]] = res

    subagent_tids: set = set()
    sqlite_seen_tids: set = set()
    if state_dbs:
        con = open_sqlite_ro(state_dbs[0])
        if con:
            try:
                cols = {r[1] for r in con.execute("PRAGMA table_info(threads)").fetchall()}
                if "id" in cols and "created_at" in cols:
                    sel_cols = [
                        c for c in ("id", "created_at", "tokens_used", "model", "cwd", "title", "first_user_message", "preview", "source")
                        if c in cols
                    ]
                    for row in con.execute(f"SELECT {', '.join(sel_cols)} FROM threads").fetchall():
                        rec = dict(zip(sel_cols, row))
                        dt = parse_ts(rec.get("created_at"))
                        if not dt or dt.year != agg.year:
                            continue
                        sid = str(rec.get("id"))
                        sqlite_seen_tids.add(sid)
                        if sid in imported_skip_tids:
                            continue
                        src_str = str(rec.get("source") or "")
                        is_subagent = "subagent" in src_str
                        parent_tid = None
                        if is_subagent:
                            subagent_tids.add(sid)
                            try:
                                so = json.loads(src_str)
                                parent_tid = ((so.get("subagent") or {}).get("thread_spawn") or {}).get("parent_thread_id")
                            except Exception:
                                pass

                        ro = rollout_by_tid.get(sid)
                        eff_model = rec.get("model") or (ro.get("model") if ro else None)
                        if ro and ro.get("net"):
                            net_tot, net_fresh, net_cr, net_cw, net_out = ro["net"]
                            # For subagents, attribute real net delta to parent thread (or self) without inflating session count
                            target_sid = str(parent_tid) if (is_subagent and parent_tid) else sid
                            if not is_subagent:
                                title = rec.get("title") or rec.get("first_user_message") or rec.get("preview") or ""
                                agg.add_session_meta("codex", sid, dt, tokens=0, model=eff_model, cwd=rec.get("cwd"), title=title)
                            agg.add_assistant_message(
                                "codex", target_sid, dt, model=eff_model, tokens=net_tot,
                                input_tokens=net_fresh, cache_read_tokens=net_cr, cache_write_tokens=net_cw,
                                output_tokens=net_out, tool_calls=ro.get("tools") or None,
                            )
                        elif not is_subagent:
                            # Fallback to SQLite total only for genuine non-subagent threads (never count inherited subagent totals!)
                            title = rec.get("title") or rec.get("first_user_message") or rec.get("preview") or ""
                            agg.add_session_meta(
                                "codex",
                                sid,
                                dt,
                                tokens=int(rec.get("tokens_used") or 0),
                                model=eff_model,
                                cwd=rec.get("cwd"),
                                title=title,
                            )
                            if ro and ro.get("tools"):
                                agg.add_assistant_message("codex", sid, dt, model=eff_model, tool_calls=ro["tools"])
            except Exception:
                pass
            finally:
                con.close()

    # Ingest any rollout JSONLs not present in SQLite (e.g. if state.sqlite was missing)
    for tid, ro in rollout_by_tid.items():
        if tid in sqlite_seen_tids or tid in imported_skip_tids:
            continue
        dt = ro.get("dt")
        if not dt or dt.year != agg.year:
            continue
        if ro.get("net"):
            net_tot, net_fresh, net_cr, net_cw, net_out = ro["net"]
            agg.add_assistant_message(
                "codex", tid, dt, model=ro.get("model"), tokens=net_tot,
                input_tokens=net_fresh, cache_read_tokens=net_cr, cache_write_tokens=net_cw,
                output_tokens=net_out, tool_calls=ro.get("tools") or None,
            )

    history_sessions_counted = set()
    if hist_file.exists():
        try:
            with open(hist_file, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    dt = parse_ts(obj.get("ts") or obj.get("timestamp"))
                    if not dt or dt.year != agg.year:
                        continue
                    sid = str(obj.get("session_id") or "hist")
                    if sid in imported_skip_tids or sid in subagent_tids:
                        continue
                    txt = str(obj.get("text") or "")
                    if txt.strip():
                        agg.add_user_message("codex", sid, dt, txt)
                        history_sessions_counted.add(sid)
        except OSError:
            pass

    if state_dbs:
        con = open_sqlite_ro(state_dbs[0])
        if con:
            try:
                cols = {r[1] for r in con.execute("PRAGMA table_info(threads)").fetchall()}
                if "id" in cols and "created_at" in cols:
                    msg_col = "first_user_message" if "first_user_message" in cols else ("title" if "title" in cols else None)
                    cwd_col = "cwd" if "cwd" in cols else None
                    if msg_col:
                        q = f"SELECT id, created_at, {msg_col}" + (f", {cwd_col}" if cwd_col else "") + " FROM threads"
                        for row in con.execute(q).fetchall():
                            sid = str(row[0])
                            if sid in history_sessions_counted or sid in imported_skip_tids or sid in subagent_tids:
                                continue
                            cwd = row[3] if cwd_col else None
                            ro = rollout_by_tid.get(sid)
                            ro_msgs = ro.get("user_msgs") if ro else None
                            if ro_msgs:
                                for u_dt, u_txt in ro_msgs:
                                    if u_dt.year == agg.year and u_txt.strip():
                                        agg.add_user_message("codex", sid, u_dt, u_txt, cwd=cwd)
                                continue
                            dt = parse_ts(row[1])
                            txt = str(row[2] or "")
                            if dt and dt.year == agg.year and txt.strip():
                                agg.add_user_message("codex", sid, dt, txt, cwd=cwd)
            except Exception:
                pass
            finally:
                con.close()


def scan_antigravity(agg: Aggregator, home: Path):
    base = home / ".gemini" / "antigravity" / "brain"
    if not base.exists():
        return
    logs = glob.glob(str(base / "*" / ".system_generated" / "logs" / "transcript.jsonl"))
    if not logs:
        return
    agg.mark_harness_detected("antigravity", len(logs))
    year_str = f'"{agg.year}-'

    for fp in logs:
        sid = Path(fp).parents[2].name
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if "SKILL.md" in line and year_str in line:
                        for sk in RE_SKILL_MD.findall(line):
                            agg.add_skill_use("antigravity", sid, sk)
                    if '"USER_INPUT"' not in line and '"PLANNER_RESPONSE"' not in line:
                        continue
                    if year_str not in line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    etype = obj.get("type")
                    dt = parse_ts(obj.get("created_at") or obj.get("timestamp"))
                    if not dt or dt.year != agg.year:
                        continue
                    if etype == "USER_INPUT":
                        txt = extract_text_from_content(obj.get("content"))
                        if txt.strip():
                            agg.add_user_message("antigravity", sid, dt, txt)
                    elif etype == "PLANNER_RESPONSE":
                        in_t = int(obj.get("input_tokens") or 0)
                        out_t = int(obj.get("output_tokens") or 0)
                        cr_t = int(obj.get("cache_read_tokens") or 0)
                        tokens = in_t + out_t + cr_t
                        tcs = []
                        raw_tcs = obj.get("tool_calls")
                        if isinstance(raw_tcs, list):
                            for tc in raw_tcs:
                                if isinstance(tc, dict) and tc.get("name"):
                                    tcs.append(tc["name"])
                                elif isinstance(tc, str):
                                    tcs.append(tc)
                        agg.add_assistant_message(
                            "antigravity", sid, dt, model=obj.get("model"), tokens=tokens,
                            input_tokens=in_t, cache_read_tokens=cr_t, output_tokens=out_t,
                            tool_calls=tcs,
                        )
        except OSError:
            continue


def _scan_pi_jsonl(agg: Aggregator, harness_id: str, fp: str):
    """Shared parser for Pi-format JSONL session transcripts (Pi, Cindy pi-agent, OpenClaw)."""
    sid = Path(fp).stem
    cur_model = None
    cur_cwd = None
    year_str = f'"{agg.year}-'
    try:
        with open(fp, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if "SKILL.md" in line and year_str in line:
                    for sk in RE_SKILL_MD.findall(line):
                        agg.add_skill_use(harness_id, sid, sk)
                if '"type":"session"' not in line and '"type":"model_change"' not in line and '"type":"message"' not in line:
                    if '"type": "session"' not in line and '"type": "model_change"' not in line and '"type": "message"' not in line:
                        continue
                if len(line) > 300_000 and '"role":"toolResult"' in line:
                    continue
                if '"role":"toolResult"' in line or '"role": "toolResult"' in line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                etype = obj.get("type")
                if etype == "session":
                    cur_cwd = obj.get("cwd")
                    dt = parse_ts(obj.get("timestamp"))
                    if dt and dt.year == agg.year:
                        agg.add_session_meta(harness_id, sid, dt, cwd=cur_cwd)
                elif etype == "model_change":
                    cur_model = obj.get("modelId") or obj.get("model")
                elif etype == "message":
                    if year_str not in line and '"timestamp":' not in line:
                        continue
                    dt = parse_ts(obj.get("timestamp"))
                    msg = obj.get("message")
                    if not isinstance(msg, dict):
                        continue
                    if not dt:
                        dt = parse_ts(msg.get("timestamp"))
                    if not dt or dt.year != agg.year:
                        continue
                    role = msg.get("role")
                    if role == "user":
                        txt = extract_text_from_content(msg.get("content"))
                        if txt.strip():
                            agg.add_user_message(harness_id, sid, dt, txt, cwd=cur_cwd)
                    elif role == "assistant":
                        m_name = msg.get("model") or cur_model
                        usage = msg.get("usage") if isinstance(msg.get("usage"), dict) else {}
                        in_t = int(usage.get("input") or 0)
                        out_t = int(usage.get("output") or 0)
                        cr_t = int(usage.get("cacheRead") or 0)
                        cw_t = int(usage.get("cacheWrite") or 0)
                        tokens = int(usage.get("totalTokens") or (in_t + out_t + cr_t + cw_t))
                        tcs = []
                        content = msg.get("content")
                        if isinstance(content, list):
                            for b in content:
                                if isinstance(b, dict) and b.get("type") in ("toolCall", "tool_use") and b.get("name"):
                                    tcs.append(b["name"])
                        agg.add_assistant_message(
                            harness_id, sid, dt, model=m_name, tokens=tokens,
                            input_tokens=in_t, cache_read_tokens=cr_t, cache_write_tokens=cw_t, output_tokens=out_t,
                            tool_calls=tcs,
                        )
    except OSError:
        pass


def scan_pi(agg: Aggregator, home: Path):
    base = home / ".pi" / "agent" / "sessions"
    if not base.exists():
        return
    files = glob.glob(str(base / "**" / "*.jsonl"), recursive=True)
    if not files:
        return
    agg.mark_harness_detected("pi", len(files))
    for fp in files:
        try:
            if datetime.fromtimestamp(os.path.getmtime(fp)).year < agg.year:
                continue
        except OSError:
            continue
        _scan_pi_jsonl(agg, "pi", fp)


def scan_grok(agg: Aggregator, home: Path):
    base = home / ".grok" / "sessions"
    if not base.exists():
        return
    chat_files = glob.glob(str(base / "*" / "*" / "chat_history.jsonl"))
    if not chat_files:
        return
    agg.mark_harness_detected("grok", len(chat_files))

    for fp in chat_files:
        sess_dir = Path(fp).parent
        sid = sess_dir.name
        # Derive session timestamp & model from events.jsonl (fast first 80 lines)
        sess_dt: Optional[datetime] = None
        sess_model: Optional[str] = None
        turn_times: List[datetime] = []
        ev_path = sess_dir / "events.jsonl"
        if ev_path.exists():
            try:
                with open(ev_path, "r", encoding="utf-8", errors="ignore") as ef:
                    for i, line in enumerate(ef):
                        if i > 120:
                            break
                        if '"turn_started"' in line or i == 0:
                            try:
                                o = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            t = parse_ts(o.get("ts") or o.get("timestamp"))
                            if t and sess_dt is None:
                                sess_dt = t
                            if o.get("type") == "turn_started":
                                if t:
                                    turn_times.append(t)
                                if o.get("model_id"):
                                    sess_model = o["model_id"]
            except OSError:
                pass
        if sess_dt is None:
            try:
                sess_dt = datetime.fromtimestamp(os.path.getmtime(fp), tz=timezone.utc).astimezone(LOCAL_TZ)
            except OSError:
                continue
        if sess_dt.year != agg.year:
            continue

        agg.add_session_meta("grok", sid, sess_dt, model=sess_model)
        user_idx = 0
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if '"type":"user"' not in line and '"type":"assistant"' not in line and '"type": "user"' not in line and '"type": "assistant"' not in line:
                        continue
                    if len(line) > 300_000:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    etype = obj.get("type")
                    if etype == "user" and not obj.get("synthetic_reason"):
                        msg_dt = turn_times[user_idx] if user_idx < len(turn_times) else sess_dt
                        user_idx += 1
                        txt = extract_text_from_content(obj.get("content"))
                        if txt.strip():
                            agg.add_user_message("grok", sid, msg_dt, txt)
                    elif etype == "assistant":
                        agg.add_assistant_message("grok", sid, sess_dt, model=sess_model)
        except OSError:
            continue


def scan_kimi_code(agg: Aggregator, home: Path):
    base_candidates = [home / ".kimi-code" / "sessions", home / ".kimi" / "sessions"]
    state_files = []
    for b in base_candidates:
        if b.exists():
            state_files.extend(glob.glob(str(b / "**" / "state.json"), recursive=True))
    if not state_files:
        return
    agg.mark_harness_detected("kimi-code", len(state_files))

    for fp in state_files:
        sess_dir = Path(fp).parent
        sid = sess_dir.name
        try:
            st = json.loads(Path(fp).read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        if not isinstance(st, dict):
            continue
        dt = parse_ts(st.get("createdAt") or st.get("updatedAt"))
        if not dt or dt.year != agg.year:
            continue
        cwd = st.get("workDir")
        title = st.get("title") or st.get("lastPrompt") or ""
        cur_model = "kimi-k3"
        wire = sess_dir / "agents" / "main" / "wire.jsonl"
        got_wire_msgs = False
        if wire.exists():
            try:
                with open(wire, "r", encoding="utf-8", errors="ignore") as wf:
                    for line in wf:
                        if '"modelAlias"' not in line and '"turn.prompt"' not in line:
                            continue
                        try:
                            o = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if o.get("type") == "config.update" and o.get("modelAlias"):
                            cur_model = str(o["modelAlias"])
                        elif o.get("type") == "turn.prompt":
                            t = parse_ts(o.get("time")) or dt
                            inp = extract_text_from_content(o.get("input"))
                            if inp.strip():
                                agg.add_user_message("kimi-code", sid, t, inp, cwd=cwd)
                                got_wire_msgs = True
            except OSError:
                pass
        agg.add_session_meta("kimi-code", sid, dt, model=cur_model, cwd=cwd, title=title)
        if not got_wire_msgs and title:
            agg.add_user_message("kimi-code", sid, dt, str(title), cwd=cwd)


CINDY_AGENT_KIND_MAP = {
    "cc": "claude-code",
    "claude": "claude-code",
    "claude-code": "claude-code",
    "codex": "codex",
    "cursor": "cursor",
}


def _peek_jsonl_first_ts(path: str) -> Optional[datetime]:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for i, line in enumerate(f):
                if i >= 25:
                    break
                if '"timestamp"' not in line and '"ts"' not in line and '"createdAt"' not in line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    dt = parse_ts(obj.get("timestamp") or obj.get("ts") or obj.get("createdAt") or obj.get("sentAtMs"))
                    if dt:
                        return dt
    except OSError:
        pass
    return None


def discover_wrapper_links(agg: Aggregator, home: Path):
    """Pre-scan multi-engine wrappers (e.g. Cindy) to distinguish live SDK dual-writes from historical imports."""
    if not agg.dedup_enabled:
        return
    candidate_dirs = []
    for app in ("CindyGlobal", "Cindy"):
        candidate_dirs.extend(get_app_support_dirs(home, app))
    dbs = []
    for d in candidate_dirs:
        dbs.extend(glob.glob(str(d / "cindy-*.db")))
    if not dbs:
        return

    # Index Claude Code JSONL paths lazily only if needed
    cc_path_by_sid: Optional[Dict[str, str]] = None

    for db in dbs:
        con = open_sqlite_ro(db)
        if not con:
            continue
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "sessions" not in tables:
                continue
            scols = {r[1] for r in con.execute("PRAGMA table_info(sessions)").fetchall()}
            if not {"id", "agent_kind", "sdk_session_id"}.issubset(scols):
                continue
            sel = ["id", "agent_kind", "sdk_session_id"]
            if "created_at" in scols:
                sel.append("created_at")
            if "source" in scols:
                sel.append("source")
            msg_min_map: Dict[str, Optional[datetime]] = {}
            if "messages" in tables:
                mcols = {r[1] for r in con.execute("PRAGMA table_info(messages)").fetchall()}
                if {"session_id", "created_at"}.issubset(mcols):
                    for m_sid, min_ts in con.execute("SELECT session_id, MIN(created_at) FROM messages GROUP BY session_id").fetchall():
                        msg_min_map[str(m_sid)] = parse_ts(min_ts)

            for row in con.execute(f"SELECT {', '.join(sel)} FROM sessions").fetchall():
                rec = dict(zip(sel, row))
                ak = str(rec.get("agent_kind") or "").strip().lower()
                sdk_id = str(rec.get("sdk_session_id") or "").strip()
                native_h = CINDY_AGENT_KIND_MAP.get(ak)
                if not native_h or not sdk_id or "/" in sdk_id or "\\" in sdk_id:
                    continue
                src_low = str(rec.get("source") or "").lower()
                sess_dt = parse_ts(rec.get("created_at"))
                native_first_dt = msg_min_map.get(str(rec["id"]))
                if native_h == "claude-code":
                    if cc_path_by_sid is None:
                        cc_path_by_sid = {
                            Path(p).stem: p for p in glob.glob(str(home / ".claude" / "projects" / "*" / "*.jsonl"))
                        }
                    cc_fp = cc_path_by_sid.get(sdk_id)
                    if cc_fp:
                        peek_dt = _peek_jsonl_first_ts(cc_fp)
                        if peek_dt and (native_first_dt is None or peek_dt < native_first_dt):
                            native_first_dt = peek_dt

                is_import = ("import" in src_low or "migrat" in src_low) or (
                    sess_dt is not None
                    and native_first_dt is not None
                    and (sess_dt - native_first_dt).total_seconds() > 86400
                )
                if not is_import:
                    if agg.dedup_owner in ("auto", "wrapper"):
                        agg.register_owner_override(native_h, sdk_id, "cindy", "wrapper_sync")
                else:
                    if agg.dedup_owner == "wrapper":
                        agg.register_owner_override(native_h, sdk_id, "cindy", "import")
        except Exception:
            pass
        finally:
            con.close()


def scan_cindy(agg: Aggregator, home: Path):
    candidate_dirs = []
    for app in ("CindyGlobal", "Cindy"):
        candidate_dirs.extend(get_app_support_dirs(home, app))
    if not candidate_dirs:
        return

    dbs = []
    pi_files = []
    for d in candidate_dirs:
        dbs.extend(glob.glob(str(d / "cindy-*.db")))
        pi_root = d / "pi-agent-home" / "sessions"
        if pi_root.exists():
            for root, _, files in os.walk(pi_root):
                for fn in files:
                    if fn.endswith(".jsonl"):
                        pi_files.append(os.path.join(root, fn))

    if not dbs and not pi_files:
        return
    agg.mark_harness_detected("cindy", len(dbs) + len(pi_files))

    pi_realpaths = {os.path.realpath(fp) for fp in pi_files}
    pi_stems = {Path(fp).stem for fp in pi_files}

    for db in dbs:
        con = open_sqlite_ro(db)
        if not con:
            continue
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            session_meta_map: Dict[str, Dict[str, Any]] = {}
            skip_pi_sids: set = set()
            native_covered_until: Dict[str, Optional[datetime]] = {}
            if "sessions" in tables:
                scols = {r[1] for r in con.execute("PRAGMA table_info(sessions)").fetchall()}
                if "id" in scols:
                    sel = [
                        c for c in ("id", "working_dir", "model", "agent_kind", "sdk_session_id", "total_token_usage", "created_at")
                        if c in scols
                    ]
                    for row in con.execute(f"SELECT {', '.join(sel)} FROM sessions").fetchall():
                        rec = dict(zip(sel, row))
                        sid_s = str(rec["id"])
                        session_meta_map[sid_s] = rec
                        sdk_id = str(rec.get("sdk_session_id") or "").strip()
                        ak = str(rec.get("agent_kind") or "").strip().lower()
                        if agg.dedup_enabled and sdk_id:
                            # Case 1: Cindy's own pi-agent-home JSONL is already queued for scanning (richer tokens/models/skills)
                            if (
                                (os.path.exists(sdk_id) and os.path.realpath(sdk_id) in pi_realpaths)
                                or Path(sdk_id).stem in pi_stems
                            ):
                                skip_pi_sids.add(sid_s)
                                agg.dedup_stats["wrapper_internal_deduped"] += 1
                                agg.dedup_stats["pairs"]["cindy (db ~= pi-agent-home)"] += 1
                                continue
                            # Case 2: Underlying native SDK session was already ingested (either merged to cindy or kept in native)
                            native_h = CINDY_AGENT_KIND_MAP.get(ak)
                            if native_h and (native_h, sdk_id) in agg.ingested_native_sids:
                                native_covered_until[sid_s] = agg.native_session_last_dt.get((native_h, sdk_id))
                                continue
                        # Case 3: DB-only session (no richer external JSONL on disk) — preserve session-level token total
                        tok = int(rec.get("total_token_usage") or 0)
                        sess_dt = parse_ts(rec.get("created_at"))
                        if tok > 0 and sess_dt and sess_dt.year == agg.year:
                            agg.add_session_meta(
                                "cindy", sid_s, sess_dt, tokens=tok, model=rec.get("model"), cwd=rec.get("working_dir")
                            )

            if "messages" in tables:
                mcols = {r[1] for r in con.execute("PRAGMA table_info(messages)").fetchall()}
                if {"session_id", "role", "content", "created_at"}.issubset(mcols):
                    for sid, role, content, created_at in con.execute(
                        "SELECT session_id, role, content, created_at FROM messages"
                    ).fetchall():
                        sid_s = str(sid)
                        if sid_s in skip_pi_sids:
                            continue
                        dt = parse_ts(created_at)
                        if not dt or dt.year != agg.year:
                            continue
                        if sid_s in native_covered_until:
                            cov = native_covered_until[sid_s]
                            if cov is None or dt <= cov + timedelta(minutes=5):
                                continue
                        meta = session_meta_map.get(sid_s) or {}
                        cwd, model = meta.get("working_dir"), meta.get("model")
                        if role == "user":
                            txt = extract_text_from_content(content)
                            if txt.strip():
                                agg.add_user_message("cindy", sid_s, dt, txt, cwd=cwd)
                        elif role == "assistant":
                            agg.add_assistant_message("cindy", sid_s, dt, model=model)
        except Exception:
            pass
        finally:
            con.close()

    for fp in pi_files:
        _scan_pi_jsonl(agg, "cindy", fp)


def scan_factory(agg: Aggregator, home: Path):
    base = home / ".factory" / "sessions"
    if not base.exists():
        return
    files = glob.glob(str(base / "**" / "*.jsonl"), recursive=True)
    if not files:
        return
    agg.mark_harness_detected("factory", len(files))

    for fp in files:
        sid = Path(fp).stem
        fallback_dt = datetime.fromtimestamp(os.path.getmtime(fp), tz=timezone.utc).astimezone(LOCAL_TZ)
        cur_cwd = None
        # Check sibling settings.json for model
        cur_model = None
        settings_fp = Path(fp).with_suffix(".settings.json")
        if settings_fp.exists():
            try:
                so = json.loads(settings_fp.read_text(encoding="utf-8", errors="ignore"))
                if isinstance(so, dict):
                    cur_model = so.get("model") or so.get("modelId")
            except Exception:
                pass
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    etype = obj.get("type")
                    dt = parse_ts(obj.get("timestamp")) or fallback_dt
                    if dt.year != agg.year:
                        continue
                    if etype == "session_start":
                        cur_cwd = obj.get("cwd")
                        title = obj.get("title") or obj.get("sessionTitle") or ""
                        agg.add_session_meta("factory", sid, dt, model=cur_model, cwd=cur_cwd, title=title)
                    elif etype == "message":
                        msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj
                        role = msg.get("role")
                        if role == "user":
                            txt = extract_text_from_content(msg.get("content"))
                            if txt.strip():
                                agg.add_user_message("factory", sid, dt, txt, cwd=cur_cwd)
                        elif role == "assistant":
                            agg.add_assistant_message("factory", sid, dt, model=msg.get("model") or cur_model)
        except OSError:
            continue


def scan_amp(agg: Aggregator, home: Path):
    base = home / ".local" / "share" / "amp" / "threads"
    if not base.exists():
        return
    files = glob.glob(str(base / "*.json"))
    if not files:
        return
    agg.mark_harness_detected("amp", len(files))
    for fp in files:
        try:
            obj = json.loads(Path(fp).read_text(encoding="utf-8", errors="ignore"))
            if not isinstance(obj, dict):
                continue
            dt = parse_ts(obj.get("created"))
            if not dt or dt.year != agg.year:
                continue
            sid = str(obj.get("id") or Path(fp).stem)
            agg.add_session_meta("amp", sid, dt)
            for m in obj.get("messages") or []:
                if not isinstance(m, dict):
                    continue
                role = m.get("role")
                m_dt = parse_ts(m.get("timestamp")) or dt
                if role == "user":
                    txt = extract_text_from_content(m.get("content"))
                    if txt.strip():
                        agg.add_user_message("amp", sid, m_dt, txt)
                elif role == "assistant":
                    agg.add_assistant_message("amp", sid, m_dt, model=m.get("model"))
        except Exception:
            continue


def scan_zed(agg: Aggregator, home: Path):
    dbs = []
    for d in get_app_support_dirs(home, "Zed"):
        p = d / "threads" / "threads.db"
        if p.exists():
            dbs.append(str(p))
    if not dbs:
        return
    agg.mark_harness_detected("zed", len(dbs))
    for db in dbs:
        con = open_sqlite_ro(db)
        if not con:
            continue
        try:
            cols = {r[1] for r in con.execute("PRAGMA table_info(threads)").fetchall()}
            if "id" in cols and "updated_at" in cols:
                ts_col = "created_at" if "created_at" in cols else "updated_at"
                for tid, summary, ts in con.execute(f"SELECT id, summary, {ts_col} FROM threads").fetchall():
                    dt = parse_ts(ts)
                    if dt and dt.year == agg.year:
                        agg.add_session_meta("zed", str(tid), dt, title=str(summary or ""))
                        if summary:
                            agg.add_user_message("zed", str(tid), dt, str(summary))
        except Exception:
            pass
        finally:
            con.close()


def scan_openclaw(agg: Aggregator, home: Path):
    dbs = []
    for b in sorted(home.glob(".*claw")):
        if b.is_dir():
            dbs.extend(glob.glob(str(b / "agents" / "*" / "agent" / "*.sqlite")))
    if not dbs:
        return
    agg.mark_harness_detected("openclaw", len(dbs))
    for db in dbs:
        con = open_sqlite_ro(db)
        if not con:
            continue
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "transcript_events" not in tables:
                continue
            cur_models: Dict[str, str] = {}
            for sid, created_at, ev_json in con.execute(
                "SELECT session_id, created_at, event_json FROM transcript_events ORDER BY seq"
            ).fetchall():
                try:
                    obj = json.loads(ev_json)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                dt = parse_ts(obj.get("timestamp") or created_at)
                if not dt or dt.year != agg.year:
                    continue
                etype = obj.get("type")
                if etype == "model_change" and obj.get("modelId"):
                    cur_models[str(sid)] = str(obj["modelId"])
                elif etype == "session":
                    agg.add_session_meta("openclaw", str(sid), dt, cwd=obj.get("cwd"))
                elif etype == "message" and isinstance(obj.get("message"), dict):
                    msg = obj["message"]
                    role = msg.get("role")
                    if role == "user":
                        txt = extract_text_from_content(msg.get("content"))
                        if txt.strip():
                            agg.add_user_message("openclaw", str(sid), dt, txt)
                    elif role == "assistant":
                        agg.add_assistant_message("openclaw", str(sid), dt, model=msg.get("model") or cur_models.get(str(sid)))
        except Exception:
            pass
        finally:
            con.close()


def scan_qoder_family(agg: Aggregator, home: Path, harness_id: str, dot_dir: str, app_name: str, env_var: Optional[str] = None):
    q_dirs = []
    if env_var and os.environ.get(env_var) and Path(os.environ[env_var]).exists():
        q_dirs.append(Path(os.environ[env_var]))
    if (home / dot_dir).exists():
        q_dirs.append(home / dot_dir)

    jsonl_files = []
    for d in q_dirs:
        jsonl_files.extend(glob.glob(str(d / "projects" / "*" / "*.jsonl")))

    vscdbs = []
    for app_dir in get_app_support_dirs(home, app_name):
        g = app_dir / "User" / "globalStorage" / "state.vscdb"
        if g.exists():
            vscdbs.append(str(g))

    if not jsonl_files and not vscdbs:
        return
    agg.mark_harness_detected(harness_id, len(jsonl_files) + len(vscdbs))

    for fp in jsonl_files:
        sid = Path(fp).stem
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    dt = parse_ts(obj.get("timestamp") or obj.get("createdAt") or obj.get("time"))
                    if not dt or dt.year != agg.year:
                        continue
                    role = (
                        obj.get("role")
                        or (obj.get("message", {}).get("role") if isinstance(obj.get("message"), dict) else None)
                        or obj.get("type")
                    )
                    content = obj.get("content") or (
                        obj.get("message", {}).get("content") if isinstance(obj.get("message"), dict) else None
                    )
                    if role == "user":
                        txt = extract_text_from_content(content)
                        if txt.strip():
                            agg.add_user_message(harness_id, sid, dt, txt, cwd=obj.get("cwd"))
                    elif role == "assistant":
                        agg.add_assistant_message(harness_id, sid, dt, model=obj.get("model"))
        except OSError:
            continue

    for db in vscdbs:
        con = open_sqlite_ro(db)
        if not con:
            continue
        try:
            rows = con.execute("SELECT key, value FROM ItemTable WHERE key LIKE 'lingma.chat.localHistory.%'").fetchall()
            for key, val in rows:
                try:
                    data = json.loads(val)
                except Exception:
                    continue
                items = data if isinstance(data, list) else (data.get("sessions") or data.get("history") or [])
                if isinstance(items, list):
                    for idx, it in enumerate(items):
                        if not isinstance(it, dict):
                            continue
                        dt = parse_ts(it.get("timestamp") or it.get("createTime") or it.get("updatedAt"))
                        title = it.get("title") or it.get("query") or it.get("prompt") or ""
                        if dt and dt.year == agg.year and title:
                            agg.add_user_message(harness_id, f"{key}:{idx}", dt, str(title))
        except Exception:
            pass
        finally:
            con.close()


def scan_cursor(agg: Aggregator, home: Path):
    vscdbs = []
    for app_dir in get_app_support_dirs(home, "Cursor"):
        g = app_dir / "User" / "globalStorage" / "state.vscdb"
        if g.exists():
            vscdbs.append(("global", str(g)))
        ws = app_dir / "User" / "workspaceStorage"
        if ws.exists():
            for p in glob.glob(str(ws / "*" / "state.vscdb")):
                vscdbs.append(("ws", p))
    if not vscdbs:
        return
    agg.mark_harness_detected("cursor", len(vscdbs))

    for kind, db in vscdbs:
        con = open_sqlite_ro(db)
        if not con:
            continue
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if kind == "global" and "cursorDiskKV" in tables:
                for key, val in con.execute("SELECT key, value FROM cursorDiskKV WHERE key LIKE 'composerData:%'").fetchall():
                    try:
                        obj = json.loads(val)
                    except Exception:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    sid = str(obj.get("composerId") or key)
                    dt = parse_ts(obj.get("createdAt") or obj.get("lastUpdatedAt"))
                    name = obj.get("name") or obj.get("text") or ""
                    if dt and dt.year == agg.year:
                        agg.add_session_meta("cursor", sid, dt, title=str(name))
                        if name:
                            agg.add_user_message("cursor", sid, dt, str(name))
            if "ItemTable" in tables:
                for key, val in con.execute(
                    "SELECT key, value FROM ItemTable WHERE key IN ('workbench.panel.aichat.view.aichat.chatdata')"
                ).fetchall():
                    try:
                        data = json.loads(val)
                    except Exception:
                        continue
                    if isinstance(data, dict):
                        for tab in data.get("tabs") or []:
                            if not isinstance(tab, dict):
                                continue
                            sid = str(tab.get("tabId") or "tab")
                            for b in tab.get("bubbles") or []:
                                if not isinstance(b, dict):
                                    continue
                                dt = parse_ts(b.get("timestamp") or tab.get("lastSendTime"))
                                if b.get("type") == "user" and b.get("text"):
                                    agg.add_user_message("cursor", sid, dt, str(b["text"]))
        except Exception:
            pass
        finally:
            con.close()


def scan_vscode_copilot(agg: Aggregator, home: Path):
    chat_files = []
    for app_dir in get_app_support_dirs(home, "Code"):
        ws = app_dir / "User" / "workspaceStorage"
        if ws.exists():
            chat_files.extend(glob.glob(str(ws / "*" / "chatSessions" / "*.json")))
    if not chat_files:
        return
    agg.mark_harness_detected("vscode", len(chat_files))
    for fp in chat_files:
        try:
            obj = json.loads(Path(fp).read_text(encoding="utf-8", errors="ignore"))
            if not isinstance(obj, dict):
                continue
            sid = str(obj.get("sessionId") or Path(fp).stem)
            base_dt = parse_ts(obj.get("creationDate") or obj.get("lastMessageDate"))
            for req in obj.get("requests") or []:
                if not isinstance(req, dict):
                    continue
                dt = parse_ts(req.get("timestamp")) or base_dt
                msg = req.get("message")
                txt = msg.get("text") if isinstance(msg, dict) else extract_text_from_content(msg)
                if dt and dt.year == agg.year and txt:
                    agg.add_user_message("vscode", sid, dt, str(txt))
                model = req.get("modelId")
                if dt and dt.year == agg.year and model:
                    agg.add_assistant_message("vscode", sid, dt, model=model)
        except Exception:
            continue


def scan_gemini_cli(agg: Aggregator, home: Path):
    base = home / ".gemini" / "tmp"
    if not base.exists():
        return
    files = glob.glob(str(base / "*" / "chats" / "session-*.json"))
    if not files:
        return
    agg.mark_harness_detected("gemini-cli", len(files))

    for fp in files:
        sid = Path(fp).stem
        try:
            obj = json.loads(Path(fp).read_text(encoding="utf-8", errors="ignore"))
            msgs = obj.get("messages") if isinstance(obj, dict) else None
            if not isinstance(msgs, list):
                continue
            for m in msgs:
                if not isinstance(m, dict):
                    continue
                dt = parse_ts(m.get("timestamp"))
                if not dt or dt.year != agg.year:
                    continue
                mtype = m.get("type") or m.get("role")
                if mtype == "user":
                    txt = extract_text_from_content(m.get("content"))
                    if txt.strip():
                        agg.add_user_message("gemini-cli", sid, dt, txt)
                elif mtype in ("gemini", "assistant", "model"):
                    toks = in_t = cr_t = out_t = 0
                    tinfo = m.get("tokens")
                    if isinstance(tinfo, dict):
                        raw_in = int(tinfo.get("input") or 0)
                        cr_t = int(tinfo.get("cached") or 0)
                        in_t = max(0, raw_in - cr_t)
                        out_t = int(tinfo.get("output") or 0) + int(tinfo.get("thoughts") or 0)
                        toks = int(tinfo.get("total") or (in_t + cr_t + out_t))
                    agg.add_assistant_message(
                        "gemini-cli", sid, dt, model=m.get("model"), tokens=toks,
                        input_tokens=in_t, cache_read_tokens=cr_t, output_tokens=out_t,
                    )
        except Exception:
            continue


def scan_opencode(agg: Aggregator, home: Path):
    base = home / ".local" / "share" / "opencode"
    if not base.exists():
        return
    db = base / "opencode.db"
    sess_files = glob.glob(str(base / "storage" / "session" / "**" / "*.json"), recursive=True)
    if not db.exists() and not sess_files:
        return
    agg.mark_harness_detected("opencode", (1 if db.exists() else 0) + len(sess_files))

    db_seen_sids: set = set()
    if db.exists():
        con = open_sqlite_ro(str(db))
        if con:
            try:
                tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                sess_meta: Dict[str, Dict[str, Any]] = {}
                if "session" in tables:
                    scols = {r[1] for r in con.execute("PRAGMA table_info(session)").fetchall()}
                    if "id" in scols and "time_created" in scols:
                        sel = [c for c in ("id", "parent_id", "directory", "title", "time_created", "model") if c in scols]
                        for row in con.execute(f"SELECT {', '.join(sel)} FROM session").fetchall():
                            rec = dict(zip(sel, row))
                            sid = str(rec["id"])
                            db_seen_sids.add(sid)
                            sess_meta[sid] = rec
                            dt = parse_ts(rec.get("time_created"))
                            if dt and dt.year == agg.year and not rec.get("parent_id"):
                                agg.add_session_meta("opencode", sid, dt, model=rec.get("model"), cwd=rec.get("directory"), title=rec.get("title") or "")

                # Collect user prompt text from part table if present
                part_text_by_mid: Dict[str, List[str]] = defaultdict(list)
                if "part" in tables:
                    pcols = {r[1] for r in con.execute("PRAGMA table_info(part)").fetchall()}
                    if {"message_id", "data"}.issubset(pcols):
                        for mid, pdata in con.execute("SELECT message_id, data FROM part").fetchall():
                            if not pdata or '"text"' not in str(pdata):
                                continue
                            try:
                                po = json.loads(pdata)
                            except Exception:
                                continue
                            if isinstance(po, dict) and po.get("type") == "text" and isinstance(po.get("text"), str):
                                part_text_by_mid[str(mid)].append(po["text"])

                msg_sids_with_user: set = set()
                if "message" in tables:
                    mcols = {r[1] for r in con.execute("PRAGMA table_info(message)").fetchall()}
                    if {"id", "session_id", "time_created", "data"}.issubset(mcols):
                        for mid, sid, tc, mdata in con.execute("SELECT id, session_id, time_created, data FROM message").fetchall():
                            dt = parse_ts(tc)
                            if not dt or dt.year != agg.year:
                                continue
                            try:
                                mo = json.loads(mdata) if mdata else {}
                            except Exception:
                                continue
                            if not isinstance(mo, dict):
                                continue
                            sid_s = str(sid)
                            sm = sess_meta.get(sid_s) or {}
                            parent_id = sm.get("parent_id")
                            target_sid = str(parent_id) if parent_id else sid_s
                            role = mo.get("role")
                            if role == "user" and not parent_id:
                                txt = "\n".join(part_text_by_mid.get(str(mid), []))
                                if txt.strip():
                                    agg.add_user_message("opencode", sid_s, dt, txt, cwd=sm.get("directory"))
                                    msg_sids_with_user.add(sid_s)
                            elif role == "assistant":
                                t = mo.get("tokens") if isinstance(mo.get("tokens"), dict) else {}
                                cache = t.get("cache") if isinstance(t.get("cache"), dict) else {}
                                cr_t = max(0, int(cache.get("read") or 0))
                                cw_t = max(0, int(cache.get("write") or 0))
                                out_t = max(0, int(t.get("output") or 0) + int(t.get("reasoning") or 0))
                                raw_in = int(t.get("input") or 0)
                                # OpenCode Anthropic adapter occasionally subtracts cache.read from non-inclusive input, yielding negative input
                                in_t = max(0, raw_in + cr_t) if raw_in < 0 else raw_in
                                tot = in_t + cr_t + cw_t + out_t
                                model = mo.get("modelID") or mo.get("model") or sm.get("model")
                                agg.add_assistant_message(
                                    "opencode", target_sid, dt, model=model, tokens=tot,
                                    input_tokens=in_t, cache_read_tokens=cr_t, cache_write_tokens=cw_t, output_tokens=out_t,
                                )
                for sid_s, sm in sess_meta.items():
                    if sid_s in msg_sids_with_user or sm.get("parent_id"):
                        continue
                    dt = parse_ts(sm.get("time_created"))
                    title = str(sm.get("title") or "")
                    if dt and dt.year == agg.year and title.strip():
                        agg.add_user_message("opencode", sid_s, dt, title, cwd=sm.get("directory"))
            except Exception:
                pass
            finally:
                con.close()

    for fp in sess_files:
        try:
            obj = json.loads(Path(fp).read_text(encoding="utf-8", errors="ignore"))
            if not isinstance(obj, dict):
                continue
            sid = str(obj.get("id") or Path(fp).stem)
            if sid in db_seen_sids:
                continue
            t = obj.get("time") if isinstance(obj.get("time"), dict) else {}
            dt = parse_ts(t.get("created") or obj.get("createdAt"))
            title = obj.get("title") or ""
            if dt and dt.year == agg.year:
                agg.add_session_meta("opencode", sid, dt, cwd=obj.get("directory"), title=title)
                if title:
                    agg.add_user_message("opencode", sid, dt, title, cwd=obj.get("directory"))
        except Exception:
            continue


def scan_generic_jsonl_harness(agg: Aggregator, home: Path, harness_id: str, roots: List[Path]):
    """Generic safe adapter for local harnesses storing JSONL sessions (WorkBuddy, CodeBuddy, Hermes, T3Code, OMP, CommandCode, Devin, Windsurf, Trae, Kiro)."""
    files = []
    for r in roots:
        if r.exists():
            files.extend(glob.glob(str(r / "**" / "*.jsonl"), recursive=True))
    if not files:
        return
    agg.mark_harness_detected(harness_id, len(files))
    for fp in files[:500]:
        sid = Path(fp).stem
        fallback_dt = datetime.fromtimestamp(os.path.getmtime(fp), tz=timezone.utc).astimezone(LOCAL_TZ)
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if len(line) > 300_000:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    dt = parse_ts(obj.get("timestamp") or obj.get("createdAt") or obj.get("created_at") or obj.get("ts")) or fallback_dt
                    if dt.year != agg.year:
                        continue
                    msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj
                    role = msg.get("role") or obj.get("type")
                    if role == "user":
                        txt = extract_text_from_content(msg.get("content") or msg.get("text"))
                        if txt.strip():
                            agg.add_user_message(harness_id, sid, dt, txt, cwd=obj.get("cwd"))
                    elif role == "assistant":
                        agg.add_assistant_message(harness_id, sid, dt, model=msg.get("model") or obj.get("model"))
        except OSError:
            continue


def main():
    parser = argparse.ArgumentParser(description="Scan 28 local AI harnesses and emit a privacy-redacted annual digest JSON (separating Harness vs Model, with cross-harness dedup).")
    parser.add_argument("--year", type=int, default=datetime.now().year, help="Target calendar year (default: current year)")
    parser.add_argument("--out", type=str, required=True, help="Output path for redacted digest JSON")
    parser.add_argument("--tools", type=str, default="all", help="Comma-separated harness filter (default: all)")
    parser.add_argument(
        "--dedup-owner",
        choices=("auto", "wrapper", "native"),
        default="auto",
        help="Attribution for wrapper/SDK dual-writes & imports: auto (live wrapper -> wrapper, historical import -> native), wrapper, or native",
    )
    parser.add_argument("--no-dedup", action="store_true", help="Disable cross-harness and wrapper-SDK deduplication")
    args = parser.parse_args()

    home = Path.home()
    selected = None if args.tools == "all" else {t.strip().lower() for t in args.tools.split(",") if t.strip()}

    agg = Aggregator(year=args.year, dedup_enabled=not args.no_dedup, dedup_owner=args.dedup_owner)
    if not args.no_dedup and (selected is None or "cindy" in selected):
        discover_wrapper_links(agg, home)

    # Scan native/primary tools first so cross-harness import dedup naturally preserves the original source tool.
    adapters = [
        ("claude-code", lambda: scan_claude_code(agg, home)),
        ("codex", lambda: scan_codex(agg, home)),
        ("cursor", lambda: scan_cursor(agg, home)),
        ("antigravity", lambda: scan_antigravity(agg, home)),
        ("pi", lambda: scan_pi(agg, home)),
        ("grok", lambda: scan_grok(agg, home)),
        ("kimi-code", lambda: scan_kimi_code(agg, home)),
        ("gemini-cli", lambda: scan_gemini_cli(agg, home)),
        ("vscode", lambda: scan_vscode_copilot(agg, home)),
        ("zed", lambda: scan_zed(agg, home)),
        ("amp", lambda: scan_amp(agg, home)),
        ("factory", lambda: scan_factory(agg, home)),
        ("opencode", lambda: scan_opencode(agg, home)),
        ("qoder", lambda: scan_qoder_family(agg, home, "qoder", ".qoder", "Qoder", "QODER_CONFIG_DIR")),
        ("qoder-cn", lambda: scan_qoder_family(agg, home, "qoder-cn", ".qoder-cn", "QoderCN")),
        ("claude-desktop", lambda: scan_claude_desktop(agg, home)),
        ("openclaw", lambda: scan_openclaw(agg, home)),
        # Multi-engine wrappers & migration-capable IDEs scanned after native tools
        ("cindy", lambda: scan_cindy(agg, home)),
        ("windsurf", lambda: scan_generic_jsonl_harness(agg, home, "windsurf", [home / ".codeium" / "windsurf" / "cascade"])),
        ("trae", lambda: scan_generic_jsonl_harness(agg, home, "trae", [d / "User" / "globalStorage" for d in get_app_support_dirs(home, "Trae")])),
        ("kiro", lambda: scan_generic_jsonl_harness(agg, home, "kiro", [d / "User" / "globalStorage" for d in get_app_support_dirs(home, "Kiro")])),
        ("t3code", lambda: scan_generic_jsonl_harness(agg, home, "t3code", [home / ".t3code" / "sessions"] + [d / "sessions" for d in get_app_support_dirs(home, "T3Code")])),
        ("workbuddy", lambda: scan_generic_jsonl_harness(agg, home, "workbuddy", [home / ".workbuddy" / "sessions"] + [d / "sessions" for d in get_app_support_dirs(home, "WorkBuddy")])),
        ("codebuddy", lambda: scan_generic_jsonl_harness(agg, home, "codebuddy", [home / ".codebuddy" / "sessions"] + [d / "sessions" for d in get_app_support_dirs(home, "CodeBuddy")])),
        ("hermes", lambda: scan_generic_jsonl_harness(agg, home, "hermes", [home / ".hermes" / "sessions"])),
        ("omp", lambda: scan_generic_jsonl_harness(agg, home, "omp", [home / ".omp" / "sessions"])),
        ("commandcode", lambda: scan_generic_jsonl_harness(agg, home, "commandcode", [home / ".commandcode" / "sessions"])),
        ("devin", lambda: scan_generic_jsonl_harness(agg, home, "devin", [home / ".devin" / "sessions"])),
    ]

    for hid, fn in adapters:
        if selected is not None and hid not in selected:
            continue
        try:
            fn()
        except Exception as e:
            print(f"[warn] scanner {hid} skipped due to error: {e}", file=sys.stderr)

    digest = agg.to_digest()
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(digest, ensure_ascii=False, indent=2), encoding="utf-8")

    ov = digest["overview"]
    dd = ov.get("dedup_summary") or {}
    dedup_line = ""
    if dd.get("enabled") and (
        dd.get("wrapper_sdk_merged")
        or dd.get("wrapper_internal_deduped")
        or dd.get("cross_harness_msgs_skipped")
    ):
        dedup_line = (
            f"\n  Dedup ({dd.get('owner_policy', 'auto')}): "
            f"{dd.get('wrapper_sdk_merged', 0)} wrapper-SDK merged | "
            f"{dd.get('wrapper_internal_deduped', 0)} internal deduped | "
            f"{dd.get('cross_harness_msgs_skipped', 0)} cross-harness dup msgs skipped"
        )
    print(
        f"[ai-flipyear v2] Scanned year={args.year} -> {out_path}\n"
        f"  Harnesses detected ({len(ov['harnesses_detected'])}): {', '.join(h['label'] for h in ov['harnesses_detected']) or 'none'}\n"
        f"  Active Harnesses ({len(ov['harnesses_breakdown'])}): {', '.join(h['label'] + '(' + str(h['sessions']) + ')' for h in ov['harnesses_breakdown'])}\n"
        f"  Models detected ({len(ov['models_breakdown'])}): {', '.join(m['name'] for m in ov['models_breakdown'][:8])}\n"
        f"  Sessions: {ov['total_sessions']} | User msgs: {ov['total_user_messages']} | Active days: {ov['total_active_days']} | Tokens: {ov['total_tokens']:,}{dedup_line}"
    )


if __name__ == "__main__":
    main()
