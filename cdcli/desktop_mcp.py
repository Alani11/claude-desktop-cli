"""Bring the desktop app's own MCP servers into the terminal chats.

The CLI already loads ~/.claude.json servers, plugins, synced desktop skills and
claude.ai connectors. What it does not see are servers configured only in the
desktop app: `claude_desktop_config.json` (classic + MSIX) and enabled desktop
extensions. This writes those into one --mcp-config file, skipping any name the
CLI already has and any entry that is not runnable.
"""
from __future__ import annotations

import glob
import json
import os
import re
from pathlib import Path

from .sources import CLAUDE_JSON, HOME, LOCAL, ROAMING, _read_json

OUT = HOME / ".claude-desktop-cli" / "desktop-mcp.json"


def _cli_names() -> set[str]:
    cj = _read_json(CLAUDE_JSON) or {}
    names = set((cj.get("mcpServers") or {}).keys())
    for p in (cj.get("projects") or {}).values():
        names |= set((p.get("mcpServers") or {}).keys())
    return {n.lower() for n in names}


def _valid(cfg: dict) -> bool:
    if cfg.get("type") in ("http", "sse") or cfg.get("url"):
        return isinstance(cfg.get("url"), str) and bool(cfg["url"])
    return isinstance(cfg.get("command"), str) and bool(cfg["command"].strip())


def _sub(v, mapping: dict):
    if isinstance(v, str):
        return re.sub(r"\$\{([^}]+)\}", lambda m: str(mapping.get(m.group(1), m.group(0))), v)
    if isinstance(v, list):
        return [_sub(x, mapping) for x in v]
    if isinstance(v, dict):
        return {k: _sub(x, mapping) for k, x in v.items()}
    return v


def _extensions(root: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for mf in glob.glob(str(root / "Claude Extensions" / "*" / "manifest.json")):
        d = Path(mf).parent
        st = _read_json(root / "Claude Extensions Settings" / f"{d.name}.json") or {}
        if st.get("isEnabled") is False:
            continue
        m = _read_json(Path(mf)) or {}
        server = m.get("server") or {}
        cfg = dict(server.get("mcp_config") or {})
        if not cfg:
            continue
        user_cfg = {f"user_config.{k}": v for k, v in (st.get("userConfig") or {}).items()}
        for k, spec in (m.get("user_config") or {}).items():
            user_cfg.setdefault(f"user_config.{k}", spec.get("default", ""))
        cfg = _sub(cfg, {"__dirname": str(d), "HOME": str(HOME), "pathSeparator": os.sep, "/": os.sep, **user_cfg})
        if server.get("type") == "uv" and cfg.get("command") == "uv" and "--directory" not in cfg.get("args", []):
            cfg["args"] = ["--directory", str(d)] + list(cfg.get("args") or [])
        name = re.sub(r"[^A-Za-z0-9_-]", "-", (m.get("name") or d.name)).lower()
        out[name] = cfg
    return out


def build() -> tuple[Path | None, list[str]]:
    """Write the merged desktop-only servers. Returns (path or None, names added)."""
    if os.environ.get("CDCLI_DEMO"):
        return None, []
    taken = _cli_names()
    servers: dict[str, dict] = {}
    roots = [ROAMING / "Claude", HOME / "Library" / "Application Support" / "Claude", HOME / ".config" / "Claude"] + \
            [Path(p) for p in glob.glob(str(LOCAL / "Claude-Data" / "claude_*"))]
    for r in roots:
        cfg = _read_json(r / "claude_desktop_config.json") or {}
        for name, s in (cfg.get("mcpServers") or {}).items():
            if isinstance(s, dict) and _valid(s) and name.lower() not in taken:
                servers.setdefault(name, s)
        for name, s in _extensions(r).items():
            if _valid(s) and name.lower() not in taken:
                servers.setdefault(name, s)
    if not servers:
        return None, []
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"mcpServers": servers}, indent=1), encoding="utf-8")
    return OUT, sorted(servers)
