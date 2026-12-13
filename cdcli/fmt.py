from __future__ import annotations

import functools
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
BORDER = "#4a4946"
CODE_THEME = "monokai"            # pygments style for code blocks (Settings › Appearance)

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


# Other themes = a swap table from the dark palette above (also applied to app.tcss).
THEMES: dict[str, dict[str, str]] = {
    "dark": {},
    "light": {"#1f1f1e": "#faf9f5", "#262624": "#f0eee6", "#2e2e2c": "#e6e4da", "#2b2b29": "#ebe9e1",
              "#33322f": "#dedcd3", "#3a3936": "#d3d1c8", "#3d3c39": "#cdcbc2", "#4a4946": "#b5b3aa",
              "#3b3a37": "#d8d6cd", "#5d5c58": "#a19f97", "#e8e6df": "#1f1e1d", "#cfcdc6": "#3d3c38",
              "#9c9a93": "#66645e", "#6f6d68": "#8a8882", "#bdbbb4": "#55534e", "#8f8e8a": "#75736d",
              "#e0893f": "#b85a17", "#d97757": "#c15f3c", "#e5584f": "#c4362d", "#2fb37f": "#1d8a5f",
              "#2a3f61": "#cfe0fa", "#5fb87a": "#2f8a4a", "#e5675f": "#c4362d"},
    "contrast": {"#1f1f1e": "#000000", "#262624": "#0c0c0c", "#2e2e2c": "#262626", "#2b2b29": "#1a1a1a",
                 "#33322f": "#5a5a5a", "#3a3936": "#6a6a6a", "#3d3c39": "#707070", "#4a4946": "#8a8a8a",
                 "#e8e6df": "#ffffff", "#cfcdc6": "#f2f2f2", "#9c9a93": "#d0d0d0", "#6f6d68": "#ababab",
                 "#e0893f": "#ffa24d", "#2fb37f": "#3ddc97", "#e5584f": "#ff6b61"},
}
TABLE: dict[str, str] = {}          # the active swap table
CODE_THEMES = ["monokai", "dracula", "github-dark", "one-dark", "nord", "gruvbox-dark", "solarized-dark",
               "solarized-light", "gruvbox-light", "friendly", "vs"]


def apply_theme(name: str, code_theme: str | None = None) -> dict[str, str]:
    """Swap the palette before the UI modules import it. Returns the swap table (for the CSS)."""
    global CODE_THEME
    if code_theme in CODE_THEMES:
        CODE_THEME = code_theme
    table = THEMES.get(name) or {}
    TABLE.update(table)
    g = globals()
    for k in ("BG", "BG_ACTIVE", "BG_CHIP", "FG", "FG2", "DIM", "FAINT", "RULE", "ORANGE", "RED", "GREEN", "BORDER"):
        g[k] = table.get(g[k], g[k])
    for k, v in CAT_COLORS.items():
        CAT_COLORS[k] = table.get(v, v)
    return table


def themed_css(css: str, table: dict[str, str]) -> str:
    return re.sub(r"#[0-9a-fA-F]{6}", lambda m: table.get(m.group(0).lower(), m.group(0)), css) if table else css


@functools.lru_cache(maxsize=256)       # code blocks re-render on every stream delta
def highlight(code: str, lang: str) -> Text:
    """Syntax colours for a code block (Settings › Appearance › Code theme)."""
    from rich.syntax import Syntax
    try:
        t = Syntax(code, lang or "text", theme=CODE_THEME, background_color=BG_CHIP).highlight(code)
    except Exception:
        t = Text(code, style=FG2)
    t.rstrip()
    return t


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
    in_code, lang, code = False, "", []

    def flush():
        for ln in highlight("\n".join(code), lang).split("\n"):
            out.append("  ")
            out.append_text(ln)
            out.append("\n")
        code.clear()

    for raw in src.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            if in_code:
                flush()
            in_code, lang = not in_code, line.strip()[3:].strip()
            continue
        if in_code:
            code.append(line)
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
    if code:
        flush()
    out.rstrip()
    return out
