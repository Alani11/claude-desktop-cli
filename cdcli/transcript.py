"""Parse a Claude Code JSONL transcript into desktop-style display items."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Item:
    kind: str                     # "user" | "assistant" | "thinking" | "tools"
    text: str = ""
    tools: list[dict] = field(default_factory=list)   # [{name, input}]


@dataclass
class Transcript:
    items: list[Item]
    last_usage: dict | None
    mtime: float
    truncated: bool


def _basename(p: str) -> str:
    return os.path.basename(str(p).replace("\\", "/").rstrip("/")) or str(p)


_TAG_RE = re.compile(r"<(command-name|command-message|command-args|local-command-stdout|system-reminder)>(.*?)</\1>", re.S)


def _clean_user(text: str) -> str | None:
    if text.startswith("<local-command-caveat>") or text.startswith("<system-reminder>"):
        return None
    m = re.search(r"<command-name>(.*?)</command-name>", text, re.S)
    if m:
        args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
        return (m.group(1).strip() + (" " + args.group(1).strip() if args and args.group(1).strip() else "")).strip()
    if "<local-command-stdout>" in text:
        return None
    text = _TAG_RE.sub("", text).strip()
    return text or None


def summarize_tools(tools: list[dict]) -> list[tuple[str, bool]]:
    """Desktop-style summary, e.g. 'Ran a command, read s9.png'.

    Returns segments of (text, highlighted) so file names can be emphasised.
    """
    order: list[str] = []
    buckets: dict[str, list[str]] = {}

    def add(cat: str, detail: str = ""):
        if cat not in buckets:
            buckets[cat] = []
            order.append(cat)
        buckets[cat].append(detail)

    for t in tools:
        n = t.get("name", "")
        inp = t.get("input") or {}
        if n in ("Bash", "PowerShell", "BashOutput", "Monitor"):
            add("cmd")
        elif n == "Read":
            add("read", _basename(inp.get("file_path", "")))
        elif n in ("Edit", "MultiEdit", "NotebookEdit"):
            add("edit", _basename(inp.get("file_path", inp.get("notebook_path", ""))))
        elif n == "Write":
            add("write", _basename(inp.get("file_path", "")))
        elif n in ("Grep", "Glob"):
            add("search")
        elif n in ("WebFetch", "WebSearch"):
            add("web")
        elif n in ("Agent", "Task"):
            add("agent")
        elif n == "Skill":
            add("skill", str(inp.get("skill", "")))
        elif n.startswith("mcp__"):
            parts = n.split("__")
            add("mcp:" + (parts[1] if len(parts) > 1 else n))
        else:
            add("other:" + n)

    segs: list[tuple[str, bool]] = []
    for i, cat in enumerate(order):
        items = buckets[cat]
        k = len(items)
        sep = ", " if i else ""
        if cat == "cmd":
            segs.append((sep + ("ran a command" if k == 1 else f"ran {k} commands"), False))
        elif cat in ("read", "edit", "write"):
            verb = {"read": "read", "edit": "edited", "write": "created"}[cat]
            uniq = list(dict.fromkeys(items))
            if len(uniq) == 1:
                segs.append((sep + verb + " ", False))
                segs.append((uniq[0], True))
            else:
                segs.append((sep + f"{verb} {len(uniq)} files", False))
        elif cat == "search":
            segs.append((sep + ("searched code" if k == 1 else f"ran {k} searches"), False))
        elif cat == "web":
            segs.append((sep + ("browsed the web" if k == 1 else f"made {k} web requests"), False))
        elif cat == "agent":
            segs.append((sep + ("ran an agent" if k == 1 else f"ran {k} agents"), False))
        elif cat == "skill":
            segs.append((sep + "used ", False))
            segs.append((", ".join(dict.fromkeys(items)), True))
        elif cat.startswith("mcp:"):
            segs.append((sep + "used ", False))
            segs.append((cat[4:].replace("plugin_", "").replace("claude_ai_", "").replace("_", " "), True))
        else:
            name = cat.split(":", 1)[1]
            segs.append((sep + "used " + name + (f" ×{k}" if k > 1 else ""), False))
    if segs:
        t0, h0 = segs[0]
        segs[0] = (t0[:1].upper() + t0[1:], h0)
    return segs


def tool_detail(t: dict) -> str:
    inp = t.get("input") or {}
    n = t.get("name", "")
    for key in ("description", "command", "file_path", "pattern", "url", "query", "prompt", "skill"):
        v = inp.get(key)
        if v:
            s = str(v).replace("\n", " ")
            return f"{n}: {s[:160]}"
    return n


def _read_tail(path: Path, nbytes: int, end: int | None = None) -> tuple[list[str], bool]:
    size = path.stat().st_size
    if end is not None:
        size = min(size, end)
    with open(path, "rb") as f:
        if size > nbytes:
            f.seek(size - nbytes)
            data = f.read(nbytes)
            lines = data.split(b"\n")[1:]
            truncated = True
        else:
            lines = f.read(size).split(b"\n")
            truncated = False
    return [l.decode("utf-8", "replace") for l in lines if l.strip()], truncated


def parse(path: Path, max_items: int = 160, end: int | None = None) -> Transcript:
    """Parse the transcript; `end` stops at that byte offset (the state before a live turn)."""
    mtime = path.stat().st_mtime
    budget = 6 * 1024 * 1024
    while True:
        lines, truncated = _read_tail(path, budget, end)
        items, usage = _parse_lines(lines)
        if len(items) >= max_items or not truncated or budget >= 96 * 1024 * 1024:
            break
        budget *= 4
    return Transcript(items[-max_items:], usage, mtime, truncated or len(items) > max_items)


def _parse_lines(lines: list[str]) -> tuple[list[Item], dict | None]:
    items: list[Item] = []
    last_usage = None
    pending: list[dict] = []

    def flush():
        nonlocal pending
        if pending:
            items.append(Item("tools", tools=pending))
            pending = []

    for line in lines:
        try:
            j = json.loads(line)
        except Exception:
            continue
        if j.get("isSidechain") or j.get("isMeta"):
            continue
        t = j.get("type")
        msg = j.get("message") or {}
        content = msg.get("content")
        if t == "assistant":
            if msg.get("usage") and msg.get("model") != "<synthetic>":
                last_usage = msg["usage"]
            if not isinstance(content, list):
                continue
            for b in content:
                bt = b.get("type")
                if bt == "text" and b.get("text", "").strip():
                    flush()
                    items.append(Item("assistant", text=b["text"].strip()))
                elif bt == "thinking" and (b.get("thinking") or "").strip():
                    flush()
                    items.append(Item("thinking", text=b["thinking"].strip()))
                elif bt == "tool_use":
                    pending.append({"name": b.get("name", ""), "input": b.get("input") or {}})
        elif t == "user":
            text = None
            if isinstance(content, str):
                text = content
            elif isinstance(content, list):
                texts = [b.get("text", "") for b in content if b.get("type") == "text"]
                if texts and not any(b.get("type") == "tool_result" for b in content):
                    text = "\n".join(texts)
            if text:
                cleaned = _clean_user(text)
                if cleaned:
                    flush()
                    items.append(Item("user", text=cleaned))
    flush()
    return items, last_usage
