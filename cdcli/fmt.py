from __future__ import annotations

import re
import time
from datetime import datetime

from rich.cells import cell_len
from rich.text import Text

# Palette sampled from the Claude desktop app (dark theme).
BG = "#1f1f1e"
BG_ACTIVE = "#2e2e2c"
BG_CHIP = "#2b2b29"
FG = "#e8e6df"
FG2 = "#cfcdc6"
DIM = "#9c9a93"
FAINT = "#6f6d68"
RULE = "#33322f"
ORANGE = "#e0893f"
RED = "#e5584f"
GREEN = "#2fb37f"

CAT_COLORS = {
    "Messages": "#3d84f0",
    "System tools": "#ec6a2e",
    "Skills": "#16a37b",
    "System prompt": "#e3a52a",
    "Custom agents": "#8f8e8a",
    "Memory files": "#bdbbb4",
    "Autocompact buffer": "#5d5c58",
    "Free space": "#3b3a37",
}


def tokens(n: float | int | None) -> str:
    if n is None:
        return "—"
    n = float(n)
    if n < 1000:
        return f"{int(round(n))}"
    for unit, div in (("M", 1_000_000), ("K", 1000)):
        if n >= div:
            v = round(n / div, 1)
            s = f"{v:.1f}".rstrip("0").rstrip(".")
            return f"{s}{unit}"
    return str(int(n))


def model_name(m: str | None) -> str:
    if not m:
        return "Default"
    base = m.split("[")[0]
    mm = re.match(r"claude-([a-z]+)-(\d+)-(\d+)", base)
    if mm:
        return f"{mm.group(1).capitalize()} {mm.group(2)}.{mm.group(3)}"
    mm = re.match(r"claude-([a-z]+)-(\d+)", base)
    if mm:
        return f"{mm.group(1).capitalize()} {mm.group(2)}"
    return base


PERMISSION = {
    "bypassPermissions": "Bypass permissions",
    "acceptEdits": "Accept edits",
    "plan": "Plan mode",
    "default": "Ask permissions",
    "auto": "Auto mode",
    "dontAsk": "Don't ask",
}


def clock(dt: datetime) -> str:
    h = dt.hour % 12 or 12
    return f"{h}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def reset_text(dt: datetime | None) -> str:
    if not dt:
        return "reset time unavailable"
    now = datetime.now().astimezone()
    delta = (dt - now).total_seconds()
    day = dt.strftime("%a") if (dt.date() - now.date()).days < 6 else dt.strftime("%a %d %b")
    if delta <= 0:
        rel = "now"
    else:
        d, rem = divmod(int(delta), 86400)
        h, rem = divmod(rem, 3600)
        m = rem // 60
        rel = "in " + (f"{d}d {h}h" if d else f"{h}h {m}m" if h else f"{m}m")
    return f"Resets {day} {clock(dt)} · {rel}"


def ago(ts: float) -> str:
    if not ts:
        return ""
    s = int(time.time() - ts)
    if s < 60:
        return f"{s}s ago"
    return f"{s // 60}m ago"


def lr(left: Text | str, right: Text | str, width: int, fill_style: str = "") -> Text:
    """Left text and right text on one line of exactly `width` cells."""
    left = Text(left) if isinstance(left, str) else left.copy()
    right = Text(right) if isinstance(right, str) else right
    room = width - cell_len(right.plain) - 1
    if cell_len(left.plain) > room:
        left.truncate(max(room, 1), overflow="ellipsis")
    gap = max(width - cell_len(left.plain) - cell_len(right.plain), 1)
    return Text.assemble(left, Text(" " * gap, style=fill_style), right)


def bar(parts: list[tuple[float, str]], total: float, width: int, char: str = "━") -> Text:
    """Segmented bar; every non-empty part gets at least one cell."""
    t = Text()
    if total <= 0 or width <= 0:
        return Text(char * max(width, 0), style=CAT_COLORS["Free space"])
    cells = [max(1, round(v / total * width)) if v > 0 else 0 for v, _ in parts]
    over = sum(cells) - width
    while over > 0:  # take overflow from the largest segment
        i = max(range(len(cells)), key=lambda k: cells[k])
        cells[i] -= 1
        over -= 1
    for (v, color), n in zip(parts, cells):
        if n > 0:
            t.append(char * n, style=color)
    if cell_len(t.plain) < width:
        t.append(char * (width - cell_len(t.plain)), style=parts[-1][1] if parts else RULE)
    return t


_INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


def markdown_inline(src: str) -> Text:
    out = Text(style=FG)
    in_code = False
    for raw in src.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            out.append("  " + line + "\n", style=f"{FG2} on {BG_CHIP}")
            continue
        style = FG
        if line.lstrip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                out.append("─" * min(len(line), 80) + "\n", style=RULE)
                continue
            line = "  │  ".join(cells)
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            line, style = m.group(2), f"bold {FG}"
        line = re.sub(r"^(\s*)[-*]\s+", r"\1• ", line)
        for part in _INLINE.split(line):
            if not part:
                continue
            if part.startswith("**") and part.endswith("**"):
                out.append(part[2:-2], style=f"bold {FG}")
            elif part.startswith("`") and part.endswith("`"):
                out.append(part[1:-1], style=f"{FG2} on {BG_CHIP}")
            elif part.startswith("["):
                mm = re.match(r"\[([^\]]+)\]\(([^)]+)\)", part)
                out.append(mm.group(1) if mm else part, style=f"underline {FG}")
            else:
                out.append(part, style=style)
        out.append("\n")
    out.rstrip()
    return out
