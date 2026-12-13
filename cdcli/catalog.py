"""Skills and slash commands found on disk, so `/` suggestions work before Claude starts.

Sources (same places Claude Code looks):
  ~/.claude/skills/<name>/SKILL.md            user skills          -> /<name>
  ~/.claude/commands/<name>.md                user commands        -> /<name>
  <project>/.claude/skills|commands           project skills       -> /<name>
  installed plugins (installed_plugins.json)  plugin skills/cmds   -> /<plugin>:<name>
The live CLI list (from `initialize`) is merged on top when a session starts.
"""
from __future__ import annotations

import glob
import os
import re
import time
from pathlib import Path

from .sources import CLAUDE_DIR, _read_json

_FM = re.compile(r"^---\s*\n(.*?)\n---", re.S)
_cache: dict[str, tuple[float, list[dict]]] = {}


def _frontmatter(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            head = f.read(6000)
    except OSError:
        return {}
    m = _FM.match(head)
    out: dict = {}
    if not m:
        first = next((l.strip("# ").strip() for l in head.splitlines() if l.strip()), "")
        return {"description": first[:200]}
    key = None
    for line in m.group(1).splitlines():
        kv = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if kv:
            key, val = kv.group(1), kv.group(2).strip()
            out[key] = val.strip("'\"") if val not in ("|", ">", ">-", "|-") else ""
        elif key and line.startswith((" ", "\t")):
            out[key] = (out.get(key, "") + " " + line.strip()).strip()
    return out


def _scan(base: Path, prefix: str, source: str) -> list[dict]:
    out: list[dict] = []
    for f in glob.glob(str(base / "skills" / "*" / "SKILL.md")):
        fm = _frontmatter(f)
        name = os.path.basename(os.path.dirname(f))
        out.append({"name": prefix + name, "description": fm.get("description", ""),
                    "argumentHint": fm.get("argument-hint", ""), "kind": "skill", "source": source, "path": f})
    for f in glob.glob(str(base / "commands" / "**" / "*.md"), recursive=True):
        fm = _frontmatter(f)
        rel = os.path.relpath(f, base / "commands")[:-3].replace(os.sep, ":")
        out.append({"name": prefix + rel, "description": fm.get("description", ""),
                    "argumentHint": fm.get("argument-hint", ""), "kind": "command", "source": source, "path": f})
    return out


def _plugins() -> list[dict]:
    reg = _read_json(CLAUDE_DIR / "plugins" / "installed_plugins.json") or {}
    plugins = reg.get("plugins") or {}
    settings = _read_json(CLAUDE_DIR / "settings.json") or {}
    enabled = settings.get("enabledPlugins") or {}
    out: list[dict] = []
    for key, entries in plugins.items():
        if enabled and enabled.get(key) is False:
            continue
        for e in entries if isinstance(entries, list) else [entries]:
            path = (e or {}).get("installPath")
            if path and os.path.isdir(path):
                out += _scan(Path(path), key.split("@")[0] + ":", "plugin")
                break
    return out


def scan(cwd: str | None = None, ttl: float = 30.0) -> list[dict]:
    """All skills/commands, user first, then project, then plugins. Cached for `ttl` seconds."""
    k = cwd or ""
    hit = _cache.get(k)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    items = _scan(CLAUDE_DIR, "", "user")
    if cwd and os.path.isdir(os.path.join(cwd, ".claude")):
        items += _scan(Path(cwd) / ".claude", "", "project")
    items += _plugins()
    seen: set[str] = set()
    out = []
    for it in items:
        if it["name"] not in seen:
            seen.add(it["name"])
            out.append(it)
    _cache[k] = (time.time(), out)
    return out


def slash_token(line: str, col: int) -> tuple[int, str] | None:
    """The `/word` that ends at `col` on `line`, as (start column, token) — anywhere in the text."""
    m = re.search(r"(?:^|(?<=\s))/[^\s/]*(?:/[^\s]*)?$", line[:col])
    if not m:
        return None
    tok = m.group(0)
    if "/" in tok[1:]:          # a path like /usr/bin, not a command
        return None
    return m.start(), tok
