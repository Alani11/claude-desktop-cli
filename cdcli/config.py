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
SYSTEM_PROMPT = APP_DIR / "system-prompt.md"     # Your Claude › custom instructions for dashboard chats
PROFILES_DIR = APP_DIR / "profiles"               # one CLAUDE_CONFIG_DIR per extra account
# Claude Code keeps .claude.json in the config dir when CLAUDE_CONFIG_DIR is set, else in HOME
CLAUDE_JSON = CLAUDE_DIR / ".claude.json" if os.environ.get("CLAUDE_CONFIG_DIR") else HOME / ".claude.json"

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
    "profile": "default",             # account profile (see profiles())
    # Your Claude: added to every dashboard chat's system prompt
    "you_name": "", "you_work": "", "you_prefs": "",   # + SYSTEM_PROMPT file
    # notifications
    "notify_desktop": True,           # desktop toast when a background chat finishes / needs you
    # wellbeing (0 / "" = off)
    "break_minutes": 0,               # remind to take a break after this long of continuous use
    "daily_limit_minutes": 0,         # nudge once today's dashboard time passes this
    "quiet_hours": "",                # e.g. "22-07": no toasts or bells, and a gentle note
    # appearance
    "theme": "dark",                  # see fmt.THEMES
    "code_theme": "monokai",          # pygments style for code blocks and the file editor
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


# ---------------------------------------------------------------- AI mods
# A mod is a .md file of instructions added to every dashboard chat while it is switched on.
# The built-in ones are short versions of the always-on skills, so local and provider models
# (which start with --bare and never load skills) follow them too. A mod whose first line is
# SKILL_TAG is skipped for Claude models while Always-on skills is on: those load the full skill.
MODS_DIR = APP_DIR / "mods"
SKILL_TAG = "<!-- skill: Claude models load the full skill instead -->"
DEFAULT_MODS = {
    "caveman": "Answer tersely. Drop pleasantries, hedging, filler and recaps. Short sentences and fragments are "
               "fine. Keep code, commands, paths, numbers and error text exact and complete.",
    "ponytail": "Build the simplest thing that works. Before writing code: does it need to exist, does the "
                "codebase already have it, does the standard library or an installed dependency do it? No "
                "speculative abstractions, no unused options. Fix bugs at the root cause. Never cut input "
                "validation, error handling or security. Leave one small runnable check for non-trivial logic.",
    "antislop": "For UI, web pages, user-facing copy and code comments: use the project's existing styles and "
                "components, real content instead of placeholder text, no decorative gradients or emoji, no "
                "marketing tone. Comments say why, not what. Copy is short, specific and in the user's voice.",
    "stop-slop": "In prose: cut filler openers and adverbs, use active voice with a real subject, be specific, "
                 "vary sentence length, no em dashes, no 'not X but Y' contrasts, no rhetorical questions, no "
                 "punchy closing one-liners.",
    "humanizer": "Write like a person: plain words, concrete details, no inflated vocabulary (delve, crucial, "
                 "landscape, seamless, leverage), no lists of three by reflex, no summary at the end. Keep the "
                 "meaning, facts and code unchanged.",
}


def _seed_mods() -> None:
    if MODS_DIR.exists():
        return
    MODS_DIR.mkdir(parents=True, exist_ok=True)
    for name, text in DEFAULT_MODS.items():
        (MODS_DIR / f"{name}.md").write_text(f"{SKILL_TAG}\n{text}\n", encoding="utf-8")


def mods() -> list[tuple[str, bool]]:
    """(name, switched on) for every mod file, A-Z."""
    _seed_mods()
    on = app_config().get("mods_on")
    on = set(DEFAULT_MODS) if on is None else set(on)
    return [(p.stem, p.stem in on) for p in sorted(MODS_DIR.glob("*.md"))]


def set_mod(name: str, on: bool) -> None:
    cur = {n for n, v in mods() if v}
    set_app("mods_on", sorted(cur | {name} if on else cur - {name}))


def new_mod(name: str) -> Path:
    name = re.sub(r"[^\w\- ]", "", name).strip().replace(" ", "-")[:40]
    if not name:
        raise ValueError("Give the mod a name (letters, numbers, - or _).")
    _seed_mods()
    p = MODS_DIR / f"{name}.md"
    if not p.exists():
        p.write_text("", encoding="utf-8")
    set_mod(name, True)
    return p


def mods_prompt(claude: bool) -> str:
    """The switched-on mods as one block of instructions."""
    skip_skills = claude and always_on_enabled()
    out = []
    for name, on in mods():
        if not on:
            continue
        try:
            text = (MODS_DIR / f"{name}.md").read_text(encoding="utf-8")
        except OSError:
            continue
        if text.startswith(SKILL_TAG):
            if skip_skills:
                continue
            text = text[len(SKILL_TAG):]
        if text.strip():
            out.append(f"[{name}] {text.strip()}")
    return "\n\n".join(out)


def chat_prompt(claude: bool) -> str | None:
    """Everything a dashboard chat adds to the system prompt: Your Claude, instructions, mods."""
    parts = [p for p in (branch_prompt(), mods_prompt(claude)) if p]
    return "\n\n".join(parts) or None


# --------------------------------------------------------- always-on skills
ALWAYS_ON = CLAUDE_DIR / "ALWAYS-ON.md"
ALWAYS_ON_TEMPLATE = Path(__file__).resolve().parents[1] / "extras" / "always-on-skills" / "ALWAYS-ON.md"
_IMPORT_LINE = re.compile(rb"^@ALWAYS-ON\.md[ \t]*\r?\n?", re.M)


def always_on_enabled() -> bool:
    """True when ~/.claude/CLAUDE.md imports ALWAYS-ON.md."""
    try:
        return bool(_IMPORT_LINE.search(USER_MEMORY.read_bytes()))
    except FileNotFoundError:
        return False


def always_on_skills() -> list[str]:
    """Skill names from the numbered list in ALWAYS-ON.md."""
    try:
        text = ALWAYS_ON.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return re.findall(r"^\d+\.\s+`([^`]+)`", text, re.M)


def set_always_on(on: bool) -> None:
    """Add or remove the import line in CLAUDE.md. Only that line's bytes change, so the
    file's encoding and line endings stay as they were; the old file is kept as a backup."""
    if on and not ALWAYS_ON.exists() and ALWAYS_ON_TEMPLATE.exists():
        CLAUDE_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ALWAYS_ON_TEMPLATE, ALWAYS_ON)
    data = USER_MEMORY.read_bytes() if USER_MEMORY.exists() else b""
    if on == bool(_IMPORT_LINE.search(data)):
        return
    if on:
        nl = b"\r\n" if b"\r\n" in data else b"\n"
        new = data + (nl if data and not data.endswith(b"\n") else b"") + b"@ALWAYS-ON.md" + nl
    else:
        new = _IMPORT_LINE.sub(b"", data)
    USER_MEMORY.parent.mkdir(parents=True, exist_ok=True)
    if USER_MEMORY.exists():
        shutil.copy2(USER_MEMORY, USER_MEMORY.with_name(USER_MEMORY.name + ".cdcli-backup"))
    tmp = USER_MEMORY.with_name(USER_MEMORY.name + ".cdcli-tmp")
    tmp.write_bytes(new)
    os.replace(tmp, USER_MEMORY)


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
    """What dashboard chats add to Claude's system prompt: branch prefix + Your Claude."""
    c = app_config()
    out = []
    p = (c.get("branch_prefix") or "").strip().strip("/")
    if p:
        out.append(f"When you create a new git branch, name it with the prefix '{p}/' "
                   f"(for example {p}/fix-login), unless the user asks for a specific name.")
    if (c.get("you_name") or "").strip():
        out.append(f"The user would like to be called {c['you_name'].strip()}.")
    if (c.get("you_work") or "").strip():
        out.append(f"The user's work: {c['you_work'].strip()}.")
    if (c.get("you_prefs") or "").strip():
        out.append("The user's preferences for your responses:\n" + c["you_prefs"].strip())
    try:
        extra = SYSTEM_PROMPT.read_text(encoding="utf-8").strip()
    except OSError:
        extra = ""
    if extra:
        out.append(extra)
    return "\n\n".join(out) or None


def quiet_now(spec: str | None = None, hour: int | None = None) -> bool:
    """True inside quiet hours like "22-07" (wraps midnight) or "13-14"."""
    import time
    m = re.fullmatch(r"\s*(\d{1,2})\s*-\s*(\d{1,2})\s*", spec if spec is not None else app_config().get("quiet_hours") or "")
    if not m:
        return False
    a, b = int(m.group(1)) % 24, int(m.group(2)) % 24
    h = time.localtime().tm_hour if hour is None else hour
    return a <= h < b if a < b else (h >= a or h < b) if a != b else False


def usage_today() -> int:
    import time
    try:
        return int(json.loads((APP_DIR / "wellbeing.json").read_text(encoding="utf-8")).get(time.strftime("%Y-%m-%d"), 0))
    except Exception:
        return 0


def add_usage_minute(day: str) -> int:
    """Count one active minute today (Wellbeing time limit). Returns today's total."""
    p = APP_DIR / "wellbeing.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data = {day: int(data.get(day, 0)) + 1}          # only today is kept
    APP_DIR.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data), encoding="utf-8")
    return data[day]


# ------------------------------------------------------------------- accounts
def auth_status(config_dir: str | Path | None = None) -> dict:
    """`claude auth status --json` for a profile: email, org, plan, method. Never a token."""
    if os.environ.get("CDCLI_DEMO"):
        return {"loggedIn": True, "authMethod": "claude.ai", "email": "ada@example.com",
                "orgName": "Analytical Engines", "subscriptionType": "max"}
    import shutil as _sh
    import subprocess
    exe = _sh.which("claude")
    if not exe:
        return {"loggedIn": False, "error": "claude CLI not found"}
    env = dict(os.environ)
    if config_dir:
        env["CLAUDE_CONFIG_DIR"] = str(config_dir)
    try:
        r = subprocess.run([exe, "auth", "status", "--json"], capture_output=True, text=True, timeout=30, env=env,
                           encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return json.loads(r.stdout or "{}")
    except Exception as e:
        return {"loggedIn": False, "error": str(e)}


def profiles() -> dict[str, str]:
    """Account profiles: "default" (~/.claude) plus one config dir per extra account."""
    out = {"default": str(HOME / ".claude")}
    if PROFILES_DIR.is_dir():
        out.update({p.name: str(p) for p in sorted(PROFILES_DIR.iterdir()) if p.is_dir()})
    return out


def add_profile(name: str) -> Path:
    name = re.sub(r"[^\w.-]+", "-", name.strip()).strip("-.")
    if not name or name == "default":
        raise ConfigError("Pick another profile name")
    p = PROFILES_DIR / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def account() -> dict:
    """Non-secret account details from ~/.claude.json (name, email, org)."""
    if os.environ.get("CDCLI_DEMO"):
        return {"name": "Ada Lovelace", "email": "ada@example.com", "org": "Analytical Engines", "role": "admin"}
    try:
        cj = read_json(CLAUDE_JSON)
    except ConfigError:
        cj = {}
    a = cj.get("oauthAccount") or {}
    return {"name": a.get("displayName") or "", "email": a.get("emailAddress") or "",
            "org": a.get("organizationName") or "", "role": a.get("organizationRole") or ""}


# --------------------------------------------------- terminal font & editor import
_LOCALAPP = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local")
_ROAMING = Path(os.environ.get("APPDATA") or HOME / "AppData" / "Roaming")
WT_SETTINGS = next((p for p in (_LOCALAPP / "Packages" / f"Microsoft.WindowsTerminal{x}_8wekyb3d8bbwe" / "LocalState"
                                / "settings.json" for x in ("", "Preview")) if p.exists()), None) \
    if not os.environ.get("CDCLI_DEMO") else None      # the demo never touches your real terminal


def read_jsonc(path: Path) -> dict:
    """JSON with comments and trailing commas (VS Code, Windows Terminal). Read only."""
    t = Path(path).read_text(encoding="utf-8-sig")
    t = re.sub(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', lambda m: m.group(0) if m.group(0)[0] == '"' else "", t,
               flags=re.S)
    t = re.sub(r",(\s*[}\]])", r"\1", t)
    d = json.loads(t or "{}")
    return d if isinstance(d, dict) else {}


def terminal_font() -> tuple[str, float] | None:
    """Windows Terminal's default font (profiles.defaults.font), or None if not on Windows Terminal."""
    if not WT_SETTINGS:
        return None
    try:
        f = ((read_jsonc(WT_SETTINGS).get("profiles") or {}).get("defaults") or {}).get("font") or {}
    except Exception:
        return None
    return f.get("face") or "Cascadia Mono", float(f.get("size") or 12)


def set_terminal_font(face: str | None = None, size: float | None = None) -> None:
    """Write Windows Terminal's default font. Refuses files with comments (it would lose them)."""
    if not WT_SETTINGS:
        raise ConfigError("Windows Terminal settings not found")
    text = WT_SETTINGS.read_text(encoding="utf-8-sig")
    try:
        data = json.loads(text)
    except ValueError:
        raise ConfigError("Windows Terminal settings has comments; change the font in its Settings UI")
    prof = data.setdefault("profiles", {})
    if isinstance(prof, list):                     # old format: a bare list of profiles
        raise ConfigError("old Windows Terminal settings format; change the font in its Settings UI")
    font = prof.setdefault("defaults", {}).setdefault("font", {})
    if face:
        font["face"] = face
    if size:
        font["size"] = int(size) if float(size).is_integer() else float(size)
    write_text_safe(WT_SETTINGS, json.dumps(data, indent=4, ensure_ascii=False) + "\n")


def _editor_dirs() -> dict[str, Path]:
    if os.name == "nt":
        base = _ROAMING
    elif os.uname().sysname == "Darwin":
        base = HOME / "Library" / "Application Support"
    else:
        base = HOME / ".config"
    return {"VS Code": base / "Code" / "User", "Cursor": base / "Cursor" / "User",
            "Windsurf": base / "Windsurf" / "User", "VSCodium": base / "VSCodium" / "User"}


def editors() -> list[str]:
    return [n for n, d in _editor_dirs().items() if (d / "settings.json").exists()]


_CODE_THEME_HINTS = [("dracula", "dracula"), ("monokai", "monokai"), ("one dark", "one-dark"), ("nord", "nord"),
                     ("gruvbox", "gruvbox-dark"), ("solarized light", "solarized-light"),
                     ("solarized", "solarized-dark"), ("github dark", "github-dark"), ("light", "friendly")]


def import_editor(name: str, apply: bool = True) -> list[str]:
    """Bring an editor's look (theme, code colours, font, vim) into the dashboard. Returns a report."""
    d = _editor_dirs()[name]
    s = read_jsonc(d / "settings.json")
    report = []
    theme = str(s.get("workbench.colorTheme") or "")
    if theme:
        light = "light" in theme.lower()
        code = next((v for k, v in _CODE_THEME_HINTS if k in theme.lower()), "monokai")
        if light and code in ("monokai", "dracula", "one-dark", "nord", "gruvbox-dark", "github-dark"):
            code = "friendly"
        if apply:
            set_app("theme", "light" if light else "dark")
            set_app("code_theme", code)
        report.append(f"✓ Theme {theme!r} → dashboard {'light' if light else 'dark'}, code colours {code}")
    else:
        report.append("· No colour theme set in the editor (it uses its default)")
    face = str(s.get("terminal.integrated.fontFamily") or s.get("editor.fontFamily") or "").split(",")[0].strip(" '\"")
    size = s.get("terminal.integrated.fontSize") or s.get("editor.fontSize")
    if face or size:
        if WT_SETTINGS:
            try:
                if apply:
                    set_terminal_font(face or None, size or None)
                report.append(f"✓ Font {face or '(same)'} {size or ''} → Windows Terminal (restart the tab to see it)")
            except ConfigError as e:
                report.append(f"✗ Font {face} {size or ''}: {e}")
        else:
            report.append(f"· Font {face} {size or ''}: set it in your terminal's preferences (can't be changed from here)")
    ext = (HOME / {"VS Code": ".vscode", "Cursor": ".cursor", "Windsurf": ".windsurf", "VSCodium": ".vscode-oss"}[name]
           / "extensions")
    if ext.is_dir() and any(p.name.lower().startswith("vscodevim.vim") for p in ext.iterdir()):
        report.append("· Vim keys: run /vim in the terminal CLI to turn on Claude Code's vim mode")
    return report
