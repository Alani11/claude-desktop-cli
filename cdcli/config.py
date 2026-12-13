"""Read and write settings safely.

Two stores:
  * Claude Code's own files (~/.claude/settings.json, ~/.claude/CLAUDE.md, ...). Writes are
    read-modify-write: unknown keys are kept, the JSON is validated, the old file is copied
    to `<file>.cdcli-backup`, and the new one replaces it atomically. So hooks, plugins and
    anything else you configured survive.
  * The dashboard's own preferences (~/.claude-desktop-cli/config.json): things the
    desktop app keeps in its private store (branch prefix, transcript view, ...).

CLAUDE_CONFIG_DIR is honoured like Claude Code does; CDCLI_HOME moves the dashboard store
(handy for tests).
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

HOME = Path.home()
CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude")
USER_SETTINGS = CLAUDE_DIR / "settings.json"
USER_MEMORY = CLAUDE_DIR / "CLAUDE.md"
OUTPUT_STYLES = CLAUDE_DIR / "output-styles"
AGENTS_DIR = CLAUDE_DIR / "agents"
APP_DIR = Path(os.environ.get("CDCLI_HOME") or HOME / ".claude-desktop-cli")
APP_CONFIG = APP_DIR / "config.json"

BUILTIN_STYLES = [("Default", "Claude Code's normal behaviour"),
                  ("Proactive", "Takes initiative and suggests next steps"),
                  ("Concise", "Short, direct answers"),
                  ("Explanatory", "Explains choices and patterns as it works"),
                  ("Learning", "Leaves small TODO(human) parts for you to write")]

APP_DEFAULTS = {
    "branch_prefix": "claude",
    "label_sessions": True,
    "transcript_view": "normal",      # normal | focus | thinking | verbose
    "notify_bell": True,
    "show_right_panel": True,
    "show_cli_sessions": "auto",      # auto (only when no desktop app) | on | off
    "confirm_quit": False,
}


class ConfigError(Exception):
    pass


# --------------------------------------------------------------------- json io
def read_json(path: Path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        raise ConfigError(f"{path.name} is not valid JSON ({e})") from e


def write_text_safe(path: Path, text: str) -> None:
    """Back up the old file, then replace atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".cdcli-backup"))
    tmp = path.with_name(path.name + ".cdcli-tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def write_json_text(path: Path, text: str) -> None:
    """Save raw JSON from the editor after validating it."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ConfigError(f"Not saved: invalid JSON at line {e.lineno}, column {e.colno}: {e.msg}") from e
    if not isinstance(data, dict):
        raise ConfigError("Not saved: settings must be a JSON object { ... }")
    write_text_safe(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


# ------------------------------------------------------- claude settings.json
def _dig(d: dict, dotted: str):
    cur = d
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def get_setting(key: str, path: Path = USER_SETTINGS):
    try:
        return _dig(read_json(path), key)
    except ConfigError:
        return None


def set_setting(key: str, value, path: Path = USER_SETTINGS) -> None:
    """Set (or with value None, remove) a dotted key, keeping everything else intact."""
    data = read_json(path)           # raises on a broken file: never overwrite what we can't parse
    parts = key.split(".")
    cur = data
    for p in parts[:-1]:
        nxt = cur.get(p)
        if not isinstance(nxt, dict):
            if value is None:
                return
            nxt = cur[p] = {}
        cur = nxt
    if value is None:
        cur.pop(parts[-1], None)
    else:
        cur[parts[-1]] = value
    write_text_safe(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def project_settings(cwd: str) -> Path:
    return Path(cwd) / ".claude" / "settings.json"


def project_memory(cwd: str) -> Path:
    for p in (Path(cwd) / "CLAUDE.md", Path(cwd) / ".claude" / "CLAUDE.md"):
        if p.exists():
            return p
    return Path(cwd) / "CLAUDE.md"


# ------------------------------------------------------------- output styles
def output_styles(cwd: str | None = None) -> list[tuple[str, str]]:
    out = list(BUILTIN_STYLES)
    dirs = [OUTPUT_STYLES] + ([Path(cwd) / ".claude" / "output-styles"] if cwd else [])
    for d in dirs:
        for f in sorted(d.glob("*.md")) if d.is_dir() else []:
            name, desc = f.stem, ""
            try:
                head = f.read_text(encoding="utf-8", errors="replace")[:3000]
                m = re.search(r"^name:\s*(.+)$", head, re.M)
                name = m.group(1).strip().strip("'\"") if m else name
                m = re.search(r"^description:\s*(.+)$", head, re.M)
                desc = m.group(1).strip().strip("'\"") if m else "custom style"
            except OSError:
                pass
            if all(name != n for n, _ in out):
                out.append((name, desc))
    return out


# ------------------------------------------------------------- dashboard prefs
def app_config() -> dict:
    try:
        data = read_json(APP_CONFIG)
    except ConfigError:
        data = {}
    return {**APP_DEFAULTS, **data}


def set_app(key: str, value) -> None:
    try:
        data = read_json(APP_CONFIG)
    except ConfigError:
        data = {}
    data[key] = value
    APP_DIR.mkdir(parents=True, exist_ok=True)
    tmp = APP_CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, APP_CONFIG)


def branch_prompt() -> str | None:
    """System-prompt line that makes Claude use the branch prefix (the desktop app's setting)."""
    p = (app_config().get("branch_prefix") or "").strip().strip("/")
    if not p:
        return None
    return (f"When you create a new git branch, name it with the prefix '{p}/' "
            f"(for example {p}/fix-login), unless the user asks for a specific name.")


def account() -> dict:
    """Non-secret account details from ~/.claude.json (name, email, org)."""
    if os.environ.get("CDCLI_DEMO"):
        return {"name": "Ada Lovelace", "email": "ada@example.com", "org": "Analytical Engines", "role": "admin"}
    try:
        cj = read_json(HOME / ".claude.json")
    except ConfigError:
        cj = {}
    a = cj.get("oauthAccount") or {}
    return {"name": a.get("displayName") or "", "email": a.get("emailAddress") or "",
            "org": a.get("organizationName") or "", "role": a.get("organizationRole") or ""}
