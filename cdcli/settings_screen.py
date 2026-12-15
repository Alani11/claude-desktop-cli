"""Settings, like the desktop app's: every row reads and writes the real file.

Esc closes · type in Search to filter · Tab/Shift+Tab move · Enter/Space toggle.
"""
from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widget import Widget
from textual.widgets import Button, Input, OptionList, Select, Static, Switch, TextArea
from textual.widgets.option_list import Option

from . import REPO_URL, config
from .fmt import CODE_THEMES, DIM, FAINT, FG, FG2, GREEN, ORANGE, RED

URLS = {
    "billing": "https://claude.ai/settings/billing",
    "upgrade": "https://claude.ai/upgrade",
    "usage": "https://claude.ai/settings/usage",
    "apikeys": "https://console.anthropic.com/settings/keys",
    "docs": "https://code.claude.com/docs",
    "apps": "https://claude.ai/download",
    "privacy": "https://claude.ai/settings/data-privacy-controls",
    "issues": REPO_URL + "/issues",
    "profile": "https://claude.ai/settings/general",
    "claudeai": "https://claude.ai/settings",
}

SECTIONS = [("setup", "Your setup", "☺"), ("you", "Your Claude", "✱"), ("code", "Claude Code", "</>"),
            ("local", "Models", "⌂"), ("caps", "Capabilities", "▣"), ("appearance", "Appearance", "◐"),
            ("notify", "Notifications", "◔"), ("wellbeing", "Wellbeing", "❀"), ("account", "Account & usage", "◯"),
            ("help", "Help", "?")]
THEMES = [("dark", "Dark"), ("light", "Light"), ("contrast", "High contrast")]
BREAKS = [("0", "Off"), ("30", "Every 30 min"), ("45", "Every 45 min"), ("60", "Every hour"), ("90", "Every 90 min"),
          ("120", "Every 2 hours")]
LIMITS = [("0", "Off"), ("60", "1 hour a day"), ("120", "2 hours"), ("240", "4 hours"), ("360", "6 hours"),
          ("480", "8 hours")]

MODELS = [("default", "Default (recommended)"), ("opus", "Opus"), ("sonnet", "Sonnet"),
          ("haiku", "Haiku"), ("fable", "Fable"), ("opusplan", "Opus plan · Sonnet build")]
ADVISORS = [("", "Off"), ("fable", "Fable"), ("opus", "Opus"), ("sonnet", "Sonnet")]
PERMS = [("default", "Ask permissions"), ("acceptEdits", "Accept edits"), ("plan", "Plan mode"),
         ("auto", "Auto mode"), ("bypassPermissions", "Bypass permissions")]
VIEWS = [("normal", "Normal"), ("focus", "Focus"), ("thinking", "Thinking"), ("verbose", "Verbose")]
CLI_SESS = [("auto", "Auto (when the desktop app isn't installed)"), ("on", "Always show"), ("off", "Never")]


class Row(Horizontal):
    """One setting: title, badge, description on the left, a control on the right."""

    def __init__(self, title: str, desc: str, control: Widget | None, badge: str = "", section: str = "",
                 id: str | None = None):
        super().__init__(classes="setrow", id=id)
        self.title, self.desc, self.control, self.badge, self.section = title, desc, control, badge, section
        self.search = f"{title} {desc} {badge}".lower()

    def compose(self) -> ComposeResult:
        t = Text(self.title, style=FG)
        if self.badge:
            t.append("  ")
            t.append(f" {self.badge} ", style=f"{DIM} on #33322f")
        with Vertical(classes="setrow-text"):
            yield Static(t, classes="setrow-title")
            if self.desc:
                yield Static(Text(self.desc, style=DIM), classes="setrow-desc")
        if self.control is not None:
            yield self.control


def _found_text(ms) -> str:
    """One entry per source: "colibri: 1 model (off) · Experiential: 313 models"."""
    by: dict[str, list] = {}
    for m in ms:
        by.setdefault(m.backend.removeprefix("custom:"), []).append(m)
    return " · ".join(f"{k}: {len(v)} model{'s' if len(v) != 1 else ''}{'' if any(m.running for m in v) else ' (off)'}"
                      for k, v in by.items()) + ". All of them are in the model picker (Ctrl+O)."


def _btn(label: str, bid: str) -> Button:
    return Button(label, id=bid, classes="setbtn")


def _sel(options: list[tuple[str, str]], value, sid: str) -> Select:
    vals = [v for v, _ in options]
    opts = [(label, v if v != "" else "__off__") for v, label in options]
    cur = value if value in vals else (value if value else None)
    if cur == "":
        cur = "__off__"
    if cur is not None and cur not in [o[1] for o in opts]:
        opts.insert(0, (str(cur), cur))
    return Select(opts, value=cur if cur is not None else Select.BLANK, allow_blank=cur is None,
                  id=sid, classes="setsel", compact=True)


class SettingsScreen(Screen):
    BINDINGS = [Binding("escape", "close", "Close", priority=True),
                Binding("ctrl+f", "focus_search", "Search", show=False)]

    def __init__(self, cwd: str | None = None, start: str = "setup"):
        super().__init__()
        self.cwd = cwd if cwd and os.path.isdir(cwd) else None
        self.start = start
        self._loading = True

    # --------------------------------------------------------------- layout
    def compose(self) -> ComposeResult:
        with Horizontal(id="set-top"):
            yield Static(Text(" Settings", style=f"bold {FG}"), id="set-title")
            yield Static(Text("Esc close  ✕ ", style=DIM), id="set-close")
        with Horizontal(id="set-main"):
            with Vertical(id="set-nav"):
                yield Input(placeholder="⌕  Search", id="set-search")
                nav = OptionList(id="set-sections")
                for key, label, icon in SECTIONS:
                    nav.add_option(Option(Text.assemble((f" {icon:<3} ", DIM), (label, FG)), id=key))
                yield nav
                yield Static(Text("Changes save instantly to the real files. A backup of each is kept "
                                  "as .cdcli-backup.", style=FAINT), id="set-foot")
            with VerticalScroll(id="set-body"):
                yield from self._rows()

    def _rows(self):
        app = self.app
        cfg = config.app_config()
        try:
            s = config.read_json(config.USER_SETTINGS)
            bad = None
        except config.ConfigError as e:
            s, bad = {}, str(e)
        acct = config.account()
        ident = getattr(app, "ident", None)
        plan = ((ident.plan if ident else "") or "").capitalize() or "unknown"
        n_skills = len(getattr(app, "skills", None) or []) or len(__import__("cdcli.catalog", fromlist=["x"]).scan(self.cwd))
        mcp = getattr(app, "mcp", None) or []

        # ---------------------------------------------------------- your setup
        yield Static(Text("Your setup", style=f"bold {FG}"), classes="sethead", id="h-setup")
        if bad:
            yield Static(Text(f"⚠ {bad}. Toggles below are disabled until it is fixed — use Edit.", style=RED),
                         classes="setwarn")
        yield Row("Personal instructions", "Applies to all your projects (~/.claude/CLAUDE.md).",
                  _btn("Edit", "edit-user-md"), "Local only", "setup")
        names = config.always_on_skills()
        yield Row("Always-on skills", "Load these skills at the start of every session, here and in the terminal, "
                  "without typing them: " + (", ".join(names) or "none listed yet") + ". Each one adds cost to every chat.",
                  Switch(value=config.always_on_enabled(), id="sw-alwayson"), "Local only", "setup")
        yield Row("Always-on list", "Choose which skills load and which tools Claude may use unasked "
                  "(~/.claude/ALWAYS-ON.md).", _btn("Edit", "edit-alwayson"), "Local only", "setup")
        yield Row("Auto memory", "Claude saves and uses notes between chats. Applies to every project and the terminal.",
                  Switch(value=s.get("autoMemoryEnabled", True) is not False, id="sw-automem", disabled=bool(bad)),
                  "Local only", "setup")
        styles = config.output_styles(self.cwd)
        yield Row("Output style", "How Claude structures its responses in new Code sessions.",
                  _sel([(n, n) for n, _ in styles], s.get("outputStyle") or "Default", "sel-style"), "", "setup")
        yield Row("settings.json", "Your Claude Code settings on this computer: permissions, environment variables, "
                  "hooks and output style. The terminal uses them too.", _btn("Edit", "edit-settings"), "Local only", "setup")
        if self.cwd:
            short = os.path.basename(self.cwd.rstrip("\\/")) or self.cwd
            yield Row("Project instructions", f"CLAUDE.md for this chat's folder ({short}). Shared with your team via git.",
                      _btn("Edit", "edit-proj-md"), "Project", "setup")
            yield Row("Project settings", f".claude/settings.json in {short}.", _btn("Edit", "edit-proj-settings"),
                      "Project", "setup")
        yield Row("Memory folder", "Notes auto memory has saved for each project (~/.claude/projects/*/memory).",
                  _btn("Open", "open-memory"), "", "setup")

        # --------------------------------------------------------- your claude
        yield Static(Text("Your Claude", style=f"bold {FG}"), classes="sethead", id="h-you")
        yield Row("What should Claude call you?", "So Claude knows what to call you in dashboard chats.",
                  Input(value=cfg.get("you_name") or "", id="in-you_name", classes="setinput"), "", "you")
        yield Row("What best describes your work?", "e.g. backend engineer, student, data scientist.",
                  Input(value=cfg.get("you_work") or "", id="in-you_work", classes="setinput"), "", "you")
        yield Row("Personal preferences", "How Claude should respond: tone, length, things to avoid.",
                  Input(value=cfg.get("you_prefs") or "", id="in-you_prefs", classes="setinput wide"), "", "you")
        yield Row("Instructions", "Your own system prompt for every dashboard chat, on Claude, provider and "
                  f"local models ({config.SYSTEM_PROMPT.name}). The terminal CLI doesn't use it.",
                  _btn("Edit", "edit-sysprompt"), "Dashboard", "you")
        yield Row("Mods", "Instruction snippets you switch on and off. Each one goes into every dashboard chat. "
                  "The five built-in ones are short versions of your always-on skills, so provider and local "
                  "models follow them too. Claude models skip those five while Always-on skills is on, because "
                  "they load the full skills.", _btn("New mod…", "mod-new"), "Dashboard", "you")
        for name, on in config.mods():
            yield Row(f"  {name}", "", Horizontal(_btn("Edit", f"mod-edit-{name}"),
                      Switch(value=on, id=f"mod-sw-{name}"), classes="btnrow"), "Mod", "you")
        yield Row("claude.ai profile", "Your name and preferences on claude.ai live on Anthropic's servers; "
                  "apps can't read them. Set them there for claude.ai and the desktop app.",
                  _btn("Open", "url-profile"), "", "you")

        # --------------------------------------------------------- claude code
        yield Static(Text("Claude Code", style=f"bold {FG}"), classes="sethead", id="h-code")
        yield Row("Branch prefix", "Added to the start of every branch name Claude creates.",
                  Input(value=cfg.get("branch_prefix") or "", id="in-branch", classes="setinput"), "", "code")
        yield Row("Label sessions by status", "Mark chats in the sidebar as working, needs you, ready for review or done. "
                  "Runs locally: no plan usage.", Switch(value=bool(cfg.get("label_sessions")), id="sw-labels"), "", "code")
        yield Row("Default transcript view", "How much detail chats show. Focus hides tool calls, Thinking adds "
                  "Claude's reasoning, Verbose expands every tool call. Ctrl+Y cycles it.",
                  Horizontal(*[Button(l, id=f"view-{v}", classes="seg" + (" -on" if cfg.get("transcript_view") == v else ""))
                               for v, l in VIEWS], classes="segs"), "", "code")
        yield Row("Default model", "Used by new chats and the terminal CLI (settings.json → model).",
                  _sel(MODELS, s.get("model") or "default", "sel-model"), "", "code")
        yield Row("Extended thinking", "Let Claude think before answering (alwaysThinkingEnabled).",
                  Switch(value=s.get("alwaysThinkingEnabled", True) is not False, id="sw-thinking", disabled=bool(bad)), "", "code")
        yield Row("Advisor", "A stronger model reviews Claude's work at key moments (advisorModel).",
                  _sel(ADVISORS, s.get("advisorModel") or "", "sel-advisor"), "", "code")
        yield Row("Default permission mode", "What Claude may do without asking (permissions.defaultMode).",
                  _sel(PERMS, (s.get("permissions") or {}).get("defaultMode") or "default", "sel-perm"), "", "code")
        yield Row("Response language", "Claude replies in this language, e.g. english, japanese. Empty = automatic.",
                  Input(value=s.get("language") or "", id="in-language", classes="setinput"), "", "code")
        yield Row("Auto-compact", "Summarise old messages when the context fills up (autoCompactEnabled).",
                  Switch(value=s.get("autoCompactEnabled", True) is not False, id="sw-compact", disabled=bool(bad)), "", "code")
        yield Row("Fast mode", "Faster output on models that support it (fastMode).",
                  Switch(value=bool(s.get("fastMode")), id="sw-fast", disabled=bool(bad)), "", "code")
        yield Row("Spinner tips", "Show tips while Claude works in the terminal CLI (spinnerTipsEnabled).",
                  Switch(value=s.get("spinnerTipsEnabled", True) is not False, id="sw-tips", disabled=bool(bad)), "", "code")

        # -------------------------------------------------------- local models
        from . import local_model
        yield Static(Text("Models: providers and this PC", style=f"bold {FG}"), classes="sethead", id="h-local")
        yield Row("Run a model on this PC", "Private and offline. Type /local in a chat to pick one; the chat moves "
                  "over as a copy and /claude brings it back. Works with colibri, LM Studio and Ollama "
                  "(any server with Anthropic's /v1/messages).", Horizontal(_btn("Choose…", "local-pick"),
                  _btn("Refresh", "local-refresh"), classes="btnrow"), "", "local")
        found = local_model._cache[1]
        yield Row("Found", _found_text(found) if found
                  else ("Not scanned yet: press Refresh." if not local_model._cache[0] else
                        "None. Install colibri, LM Studio (load a chat model) or Ollama, or add a server below."),
                  None, "", "local", id="local-found")
        yield Row("API providers", "Use models from any provider with an Anthropic-compatible API: add its URL, "
                  "API key and model. They show in the model picker next to Claude. Keys are encrypted for your "
                  "Windows user (keys.json), never written to config.json.",
                  Horizontal(_btn("Add provider…", "prov-add"), _btn("Edit JSON", "edit-appcfg"), classes="btnrow"),
                  "", "local")
        by_ep: dict[str, int] = {}
        for m in found:
            by_ep[m.backend] = by_ep.get(m.backend, 0) + 1
        for i, e in enumerate(cfg.get("local_endpoints") or []):
            name = e.get("name") or "custom"
            n = by_ep.get(f"custom:{name}", 0)
            key = "key from $" + e["token_env"] if e.get("token_env") else (
                "key saved" if local_model.load_key(name) else ("key in config.json" if e.get("token") else "no key"))
            yield Row(name, f"{e.get('base_url')} · {n} model{'s' if n != 1 else ''} · {key}. Add model… puts any "
                      "model id in the picker, including ones the provider doesn't list.",
                      Horizontal(_btn("Add model…", f"prov-model-{i}"), _btn("Remove", f"prov-del-{i}"),
                                 classes="btnrow"),
                      "Provider" if local_model.is_remote(e.get("base_url") or "") else "This PC", "local")
            for j, mid in enumerate(e.get("extra_models") or []):
                yield Row(f"  {mid}", f"Added by you to {name}.", _btn("Remove", f"prov-xdel-{i}-{j}"),
                          "Custom model", "local")

        # -------------------------------------------------------- capabilities
        yield Static(Text("Capabilities", style=f"bold {FG}"), classes="sethead", id="h-caps")
        on = sum(1 for m in mcp if m.get("status") == "connected")
        yield Row("Connectors", f"MCP servers and claude.ai connectors. {on} connected of {len(mcp)} in this chat."
                  if mcp else "MCP servers and claude.ai connectors (shown once a chat is open).",
                  Horizontal(_btn("Show", "caps-mcp"), _btn("Manage in CLI", "cli-mcp"), classes="btnrow"), "", "caps")
        yield Row("Skills", f"{n_skills} skills and commands. Type / in the message box to use them.",
                  _btn("Browse", "caps-skills"), "", "caps")
        yield Row("Plugins", f"{len((s.get('enabledPlugins') or {}))} enabled. Install, update or remove plugins.",
                  _btn("Open /plugin", "cli-plugin"), "", "caps")
        yield Row("Hooks", f"{sum(len(v) for v in (s.get('hooks') or {}).values())} hook groups in settings.json.",
                  Horizontal(_btn("Edit JSON", "edit-settings-hooks"), _btn("Open /hooks", "cli-hooks"), classes="btnrow"), "", "caps")
        agents = sorted(p.stem for p in config.AGENTS_DIR.glob("*.md")) if config.AGENTS_DIR.is_dir() else []
        yield Row("Custom agents", (", ".join(agents[:6]) + (" …" if len(agents) > 6 else "")) if agents
                  else "None yet. Agents are .md files in ~/.claude/agents.",
                  Horizontal(_btn("Open folder", "open-agents"), _btn("Open /agents", "cli-agents"), classes="btnrow"), "", "caps")

        # ---------------------------------------------------------- appearance
        yield Static(Text("Appearance", style=f"bold {FG}"), classes="sethead", id="h-appearance")
        yield Row("Right panel", "Environment, changes, context, connectors and usage beside the chat. Ctrl+B toggles it.",
                  Switch(value=bool(cfg.get("show_right_panel")), id="sw-panel"), "", "appearance")
        yield Row("Terminal CLI sessions", "List chats started with the `claude` command, not only desktop-app chats.",
                  _sel(CLI_SESS, cfg.get("show_cli_sessions") or "auto", "sel-clisess"), "", "appearance")
        yield Row("Theme", "Dashboard colours. Applies on restart.",
                  Horizontal(_sel(THEMES, cfg.get("theme") or "dark", "sel-theme"), _btn("Restart", "restart"),
                             classes="btnrow"), "", "appearance")
        yield Row("Code theme", "Syntax colours for code blocks in chats and the file editor.",
                  _sel([(t, t) for t in CODE_THEMES], cfg.get("code_theme") or "monokai", "sel-codetheme"), "", "appearance")
        font = config.terminal_font()
        if font:
            yield Row("Terminal font", f"Windows Terminal default font: {font[0]} {font[1]:g}pt. Saved with a backup.",
                      Horizontal(Input(value=font[0], id="in-fontface", classes="setinput"),
                                 Input(value=f"{font[1]:g}", id="in-fontsize", classes="setinput tiny"),
                                 classes="btnrow"), "", "appearance")
        else:
            yield Row("Terminal font", "Change the font in your terminal's preferences; this dashboard uses it.",
                      None, "", "appearance")
        eds = config.editors()
        yield Row("Import from another editor", ("Copy colour theme and font from " + ", ".join(eds) + ".") if eds
                  else "No VS Code, Cursor or Windsurf settings found.",
                  Horizontal(*[_btn(e, f"import-{i}") for i, e in enumerate(eds)], classes="btnrow") if eds else None,
                  "", "appearance")
        yield Row("Terminal CLI theme", "The colour theme of the interactive CLI.", _btn("Open /theme", "cli-theme"), "",
                  "appearance")

        # ------------------------------------------------------- notifications
        yield Static(Text("Notifications", style=f"bold {FG}"), classes="sethead", id="h-notify")
        yield Row("Desktop notifications", "A system notification when a background chat finishes or needs you.",
                  Horizontal(Switch(value=bool(cfg.get("notify_desktop")), id="sw-desktop"), _btn("Test", "notify-test"),
                             classes="btnrow"), "", "notify")
        yield Row("Bell", "Ring the terminal bell for the same events.",
                  Switch(value=bool(cfg.get("notify_bell")), id="sw-bell"), "", "notify")

        # ----------------------------------------------------------- wellbeing
        yield Static(Text("Wellbeing", style=f"bold {FG}"), classes="sethead", id="h-wellbeing")
        yield Row("Break reminders", "A gentle nudge after a stretch of continuous use. Time away resets it.",
                  _sel(BREAKS, str(cfg.get("break_minutes") or 0), "sel-break"), "", "wellbeing")
        yield Row("Daily time limit", f"A heads-up once today's use passes it. Today so far: {config.usage_today()} min.",
                  _sel(LIMITS, str(cfg.get("daily_limit_minutes") or 0), "sel-limit"), "", "wellbeing")
        yield Row("Quiet hours", "No bells or desktop notifications in these hours, e.g. 22-07. Empty = off.",
                  Input(value=cfg.get("quiet_hours") or "", placeholder="22-07", id="in-quiet", classes="setinput"),
                  "", "wellbeing")
        yield Row("Reflect on claude.ai", "Time limits and reflections for claude.ai itself.",
                  _btn("Open", "url-claudeai"), "", "wellbeing")

        # ------------------------------------------------------------- account
        yield Static(Text("Account & usage", style=f"bold {FG}"), classes="sethead", id="h-account")
        who = " · ".join(x for x in (acct["name"], acct["email"]) if x) or "Checking…"
        yield Row(who, f"Plan: {plan}" + (f" · {acct['org']}" if acct["org"] else ""),
                  Horizontal(_btn("Refresh", "acct-refresh"), _btn("Log out", "acct-logout"), classes="btnrow"),
                  "", "account", id="acct-row")
        prof = cfg.get("profile") or "default"
        yield Row("Accounts", f"Profile: {prof}. Each account keeps its own login, settings and chats "
                  "(a separate Claude config folder). Switching restarts the dashboard.",
                  Horizontal(_btn("Switch…", "acct-switch"), _btn("Log in…", "acct-login"), classes="btnrow"),
                  "", "account")
        yield Row("Usage", "Live plan limits with reset times are in the right panel.",
                  Horizontal(_btn("Show", "show-usage"), _btn("claude.ai", "url-usage"), classes="btnrow"), "", "account")
        yield Row("Billing", "Invoices and payment method on claude.ai.", _btn("Open", "url-billing"), "", "account")
        yield Row("Upgrade plan", "More usage and the newest models.", _btn("Open", "url-upgrade"), "", "account")
        yield Row("API keys", "Keys for the Claude API (console.anthropic.com).", _btn("Open", "url-apikeys"), "", "account")
        yield Row("Privacy", "Data and privacy controls on claude.ai.", _btn("Open", "url-privacy"), "", "account")
        yield Row("Get apps and extensions", "Desktop, mobile and browser apps.", _btn("Open", "url-apps"), "", "account")

        # ---------------------------------------------------------------- help
        yield Static(Text("Help", style=f"bold {FG}"), classes="sethead", id="h-help")
        yield Row("Keyboard shortcuts", "Every key and command in this dashboard.", _btn("Show", "show-keys"), "", "help")
        yield Row("Claude Code docs", "code.claude.com/docs", _btn("Open", "url-docs"), "", "help")
        yield Row("Doctor", "Check your Claude Code install.", _btn("Run /doctor", "cli-doctor"), "", "help")
        yield Row("Send feedback", "Report a bug or ask for a feature on GitHub.", _btn("Open", "url-issues"), "", "help")
        from . import __version__
        yield Row("About", f"claude-desktop-cli {__version__} · unofficial, not made by Anthropic.", None, "", "help")

    def on_mount(self) -> None:
        nav = self.query_one("#set-sections", OptionList)
        keys = [k for k, _, _ in SECTIONS]
        nav.highlighted = keys.index(self.start) if self.start in keys else 0
        if self.start != "setup":
            self.call_after_refresh(lambda: self._jump(self.start))
        self.query_one("#set-search", Input).focus()
        self.call_after_refresh(lambda: setattr(self, "_loading", False))
        self._load_account()

    # ------------------------------------------------------------- behaviour
    def on_resize(self, ev) -> None:
        narrow = self.size.width < 100
        self.query_one("#set-nav").display = not narrow
        self.query_one("#set-body").set_class(narrow, "narrow")

    def action_close(self) -> None:
        self.app.pop_screen()
        refresh = getattr(self.app, "settings_closed", None)
        if refresh:
            refresh()

    def action_focus_search(self) -> None:
        self.query_one("#set-search", Input).focus()

    def _jump(self, key: str) -> None:
        try:
            self.query_one(f"#h-{key}").scroll_visible(top=True, animate=False)
        except Exception:
            pass

    @on(OptionList.OptionHighlighted, "#set-sections")
    @on(OptionList.OptionSelected, "#set-sections")
    def _nav(self, ev) -> None:
        if not self._loading:
            self._jump(ev.option.id or "setup")

    @on(Input.Changed, "#set-search")
    def _filter(self, ev: Input.Changed) -> None:
        q = ev.value.strip().lower()
        shown: set[str] = set()
        for r in self.query(Row):
            r.display = not q or all(w in r.search for w in q.split())
            if r.display:
                shown.add(r.section)
        for key, _, _ in SECTIONS:
            self.query_one(f"#h-{key}").display = not q or key in shown

    def _save(self, key: str, value, label: str) -> None:
        if self._loading:
            return
        try:
            config.set_setting(key, value)
        except Exception as e:
            self.notify(f"Not saved: {e}", severity="error", timeout=8)
            return
        self.notify(f"{label} saved", timeout=2)

    @on(Switch.Changed)
    def _switch(self, ev: Switch.Changed) -> None:
        if self._loading:
            return
        v = ev.value
        sid = ev.switch.id
        app_keys = {"sw-labels": "label_sessions", "sw-panel": "show_right_panel", "sw-bell": "notify_bell",
                    "sw-desktop": "notify_desktop"}
        if sid in app_keys:
            config.set_app(app_keys[sid], v)
            self.notify("Saved", timeout=2)
            hook = getattr(self.app, "apply_app_config", None)
            if hook:
                hook()
            return
        if sid and sid.startswith("mod-sw-"):
            config.set_mod(sid[7:], v)
            self.notify(f"Mod {sid[7:]} {'on' if v else 'off'} (new and resumed chats)", timeout=2)
            return
        if sid == "sw-alwayson":
            try:
                config.set_always_on(v)
            except OSError as e:
                self.notify(f"Not saved: {e}", severity="error", timeout=8)
                return
            self.notify(f"Always-on skills {'on' if v else 'off'}. New chats pick it up.", timeout=3)
            return
        mapping = {"sw-automem": ("autoMemoryEnabled", "Auto memory"),
                   "sw-thinking": ("alwaysThinkingEnabled", "Extended thinking"),
                   "sw-compact": ("autoCompactEnabled", "Auto-compact"),
                   "sw-fast": ("fastMode", "Fast mode"),
                   "sw-tips": ("spinnerTipsEnabled", "Spinner tips")}
        if sid in mapping:
            key, label = mapping[sid]
            self._save(key, bool(v), f"{label} {'on' if v else 'off'}")

    @on(Select.Changed)
    def _select(self, ev: Select.Changed) -> None:
        if self._loading or ev.value is Select.BLANK:
            return
        v = None if ev.value == "__off__" else ev.value
        sid = ev.select.id
        if sid == "sel-style":
            self._save("outputStyle", None if v == "Default" else v, "Output style")
        elif sid == "sel-model":
            self._save("model", None if v == "default" else v, "Default model")
        elif sid == "sel-advisor":
            self._save("advisorModel", v, "Advisor")
        elif sid == "sel-perm":
            self._save("permissions.defaultMode", None if v == "default" else v, "Default permission mode")
        elif sid in ("sel-theme", "sel-codetheme", "sel-break", "sel-limit"):
            key = {"sel-theme": "theme", "sel-codetheme": "code_theme", "sel-break": "break_minutes",
                   "sel-limit": "daily_limit_minutes"}[sid]
            config.set_app(key, int(v) if sid in ("sel-break", "sel-limit") else v)
            light_code = ("solarized-light", "gruvbox-light", "friendly", "vs")
            if key == "theme" and (v == "light") != (config.app_config().get("code_theme") in light_code):
                config.set_app("code_theme", "friendly" if v == "light" else "monokai")   # keep code readable
            getattr(self.app, "apply_app_config", lambda: None)()
            self.notify("Saved" + (" · press Restart to apply" if key in ("theme", "code_theme") else ""), timeout=3)
        elif sid == "sel-clisess":
            config.set_app("show_cli_sessions", v)
            self.notify("Saved", timeout=2)
            hook = getattr(self.app, "apply_app_config", None)
            if hook:
                hook(reload_sessions=True)

    @on(Input.Submitted, ".setinput")
    @on(Input.Blurred, ".setinput")
    def _input(self, ev) -> None:
        inp = ev.input if hasattr(ev, "input") else ev.control
        v = inp.value.strip()
        if inp.id == "in-branch":
            if v != (config.app_config().get("branch_prefix") or ""):
                config.set_app("branch_prefix", v)
                self.notify(f"Branch prefix: {v or 'none'} (new chats)", timeout=2)
        elif inp.id in ("in-you_name", "in-you_work", "in-you_prefs"):
            key = inp.id[3:]
            if v != (config.app_config().get(key) or ""):
                config.set_app(key, v)
                getattr(self.app, "apply_app_config", lambda: None)()
                self.notify("Saved (new and resumed chats)", timeout=2)
        elif inp.id == "in-quiet":
            if v and not re.fullmatch(r"\s*\d{1,2}\s*-\s*\d{1,2}\s*", v):
                self.notify("Quiet hours look like 22-07", severity="warning")
            elif v != (config.app_config().get("quiet_hours") or ""):
                config.set_app("quiet_hours", v)
                getattr(self.app, "apply_app_config", lambda: None)()
                self.notify(f"Quiet hours: {v or 'off'}", timeout=2)
        elif inp.id in ("in-fontface", "in-fontsize"):
            face = self.query_one("#in-fontface", Input).value.strip()
            try:
                size = float(self.query_one("#in-fontsize", Input).value.strip() or 0)
            except ValueError:
                self.notify("Font size must be a number", severity="warning")
                return
            if (face, size) != config.terminal_font():
                try:
                    config.set_terminal_font(face or None, size or None)
                    self.notify(f"Windows Terminal font: {face} {size:g}", timeout=3)
                except Exception as e:
                    self.notify(f"Not saved: {e}", severity="error", timeout=8)
        elif inp.id == "in-language":
            if v != (config.get_setting("language") or ""):
                self._save("language", v or None, "Response language")

    def on_button_pressed(self, ev: Button.Pressed) -> None:
        ev.stop()
        bid = ev.button.id or ""
        app = self.app
        if bid.startswith("view-"):
            v = bid[5:]
            config.set_app("transcript_view", v)
            for b in self.query(".seg"):
                b.set_class(b.id == bid, "-on")
            hook = getattr(app, "apply_app_config", None)
            if hook:
                hook(rerender=True)
            self.notify(f"Transcript view: {v.capitalize()}", timeout=2)
        elif bid == "edit-user-md":
            app.push_screen(FileEditor(config.USER_MEMORY, "Personal instructions"))
        elif bid == "edit-alwayson":
            app.push_screen(FileEditor(config.ALWAYS_ON, "Always-on skills"), lambda saved: saved and self._reload())
        elif bid in ("edit-settings", "edit-settings-hooks"):
            app.push_screen(FileEditor(config.USER_SETTINGS, "settings.json", json_mode=True),
                            lambda saved: saved and self._reload())
        elif bid == "edit-proj-md" and self.cwd:
            app.push_screen(FileEditor(config.project_memory(self.cwd), "Project instructions"))
        elif bid == "edit-proj-settings" and self.cwd:
            app.push_screen(FileEditor(config.project_settings(self.cwd), "Project settings.json", json_mode=True))
        elif bid == "open-memory":
            app.handle_action(f"open:{config.CLAUDE_DIR / 'projects'}")
        elif bid == "open-agents":
            config.AGENTS_DIR.mkdir(parents=True, exist_ok=True)
            app.handle_action(f"open:{config.AGENTS_DIR}")
        elif bid == "edit-sysprompt":
            app.push_screen(FileEditor(config.SYSTEM_PROMPT, "Instructions (every dashboard chat)"),
                            lambda saved: saved and getattr(app, "apply_app_config", lambda: None)())
        elif bid == "edit-appcfg":
            app.push_screen(FileEditor(config.APP_CONFIG, "Dashboard config.json", json_mode=True),
                            lambda saved: saved and self._reload())
        elif bid == "local-pick":
            self.action_close()
            app.pick_local()
        elif bid == "local-refresh":
            self._scan_local()
        elif bid == "prov-add":
            app.push_screen(ProviderScreen(), lambda added: added and self._after_provider())
        elif bid.startswith("prov-model-"):
            app.push_screen(AddModelScreen(int(bid[11:])), lambda added: added and self._after_provider())
        elif bid.startswith("prov-xdel-"):
            i, j = (int(x) for x in bid[10:].split("-"))
            eps = config.app_config().get("local_endpoints") or []
            extra = eps[i].get("extra_models") or [] if i < len(eps) else []
            if j < len(extra):
                gone = extra.pop(j)
                eps[i]["extra_models"] = extra
                config.set_app("local_endpoints", eps)
                self.notify(f"Removed {gone}", timeout=3)
                self._after_provider()
        elif bid.startswith("prov-del-"):
            eps = config.app_config().get("local_endpoints") or []
            i = int(bid[9:])
            if i < len(eps):
                gone = eps.pop(i)
                config.set_app("local_endpoints", eps)
                from . import local_model
                local_model.delete_key(gone.get("name") or "")
                self.notify(f"Removed {gone.get('name')}", timeout=3)
                self._after_provider()
        elif bid == "mod-new":
            from .widgets import PromptScreen

            def made(name):
                if not name:
                    return
                try:
                    p = config.new_mod(name)
                except ValueError as e:
                    self.notify(str(e), severity="warning")
                    return
                app.push_screen(FileEditor(p, f"Mod: {p.stem}"), lambda _: self._reload())
            app.push_screen(PromptScreen("New mod", "Name, e.g. french-replies"), made)
        elif bid.startswith("mod-edit-"):
            name = bid[9:]
            app.push_screen(FileEditor(config.MODS_DIR / f"{name}.md", f"Mod: {name}"))
        elif bid == "restart":
            app.exit("restart")
        elif bid.startswith("import-"):
            name = config.editors()[int(bid[7:])]
            try:
                preview = config.import_editor(name, apply=False)
            except Exception as e:
                self.notify(f"Could not read {name} settings: {e}", severity="error", timeout=8)
                return
            from .widgets import PickerScreen

            def go(v):
                if v != "apply":
                    return
                rep = config.import_editor(name)
                self.notify("\n".join(rep) + "\nTheme and code colours apply after Restart.", timeout=10)
                self._reload()
            app.push_screen(PickerScreen(f"Import from {name}?", [
                ("apply", "Import", "\n    ".join(preview)), ("cancel", "Cancel", "")], "apply"), go)
        elif bid == "notify-test":
            from . import extras

            async def test():
                ok = await asyncio.to_thread(extras.toast, "Claude", "Notifications are working.", True)
                self.notify("Test notification sent: check your notification area." if ok else
                            "Couldn't show a notification (no notifier, or notifications are off for it).",
                            severity="information" if ok else "error", timeout=6)
            self.run_worker(test(), group="toast")
        elif bid == "acct-refresh":
            self._load_account()
        elif bid == "acct-logout":
            app.auth_logout()
        elif bid == "acct-switch":
            app.switch_account()
        elif bid == "acct-login":
            from .widgets import PickerScreen
            app.push_screen(PickerScreen("Log in with", [
                ("claudeai", "Claude subscription", "Pro, Max, Team or Enterprise (claude.ai)"),
                ("console", "Anthropic Console", "API usage billing"),
                ("sso", "SSO", "Your organisation's single sign-on")], "claudeai"),
                lambda v: v and app.auth_login(v))
        elif bid.startswith("url-"):
            app.handle_action(f"open:{URLS[bid[4:]]}")
        elif bid.startswith("cli-"):
            app.action_terminal("/" + bid[4:])
        elif bid == "caps-skills":
            app.action_skills()
        elif bid == "caps-mcp":
            self.action_close()
            app.handle_action("mcp:show")
        elif bid == "show-usage":
            self.action_close()
            app.handle_action("usage:show")
        elif bid == "show-keys":
            app.action_help()

    def _scan_local(self) -> None:
        from . import local_model

        async def go():
            row = self.query_one("#local-found", Row)
            row.query_one(".setrow-desc", Static).update(Text("Scanning…", style=DIM))
            ms = await asyncio.to_thread(local_model.models, True)
            txt = _found_text(ms) or \
                "None. Install colibri, LM Studio (load a chat model) or Ollama, or add a server below."
            row.query_one(".setrow-desc", Static).update(Text(txt, style=DIM))
        self.run_worker(go(), group="local-scan", exclusive=True)

    def _after_provider(self) -> None:
        """A provider or model was added or removed: show it now, then again with fresh model counts."""
        from . import local_model

        self._reload()

        async def go():
            await asyncio.to_thread(local_model.models, True)
            self._reload()
        self.run_worker(go(), group="local-scan", exclusive=True)

    def _load_account(self) -> None:
        async def go():
            st = await asyncio.to_thread(config.auth_status)
            row = self.query_one("#acct-row", Row)
            if st.get("loggedIn"):
                title = st.get("email") or "Signed in"
                plan = (st.get("subscriptionType") or "").capitalize()
                bits = [f"Plan: {plan}" if plan else "", st.get("orgName") or "",
                        {"claude.ai": "claude.ai login", "console": "Console (API)", "api_key": "API key"}.get(
                            st.get("authMethod"), st.get("authMethod") or "")]
                desc = " · ".join(b for b in bits if b)
            else:
                title, desc = "Not signed in", st.get("error") or "Use Log in… below."
            row.query_one(".setrow-title", Static).update(Text(title, style=FG))
            row.query_one(".setrow-desc", Static).update(Text(desc, style=DIM))
        self.run_worker(go(), group="acct", exclusive=True)

    def _reload(self) -> None:
        """settings.json was edited by hand: rebuild the rows from the file."""
        async def go():
            body = self.query_one("#set-body", VerticalScroll)
            self._loading = True
            await body.remove_children()
            await body.mount_all(list(self._rows()))
            self.call_after_refresh(lambda: setattr(self, "_loading", False))
        self.run_worker(go(), exclusive=True, group="reload")


class AddModelScreen(ModalScreen):
    """Add one model id to a provider, e.g. a variant it doesn't list. Tested first, savable anyway."""

    BINDINGS = [Binding("escape", "dismiss(False)", "Close", priority=True)]

    def __init__(self, index: int):
        super().__init__()
        self.index = index
        self.ep = (config.app_config().get("local_endpoints") or [{}])[index]
        self.tested: str | None = None     # the id whose test failed: the next press saves it anyway

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="prov-dlg"):
            yield Static(Text(f"Add a model to {self.ep.get('name')}", style=f"bold {FG}"), classes="dlg-title")
            yield Static(Text("The exact id the provider uses, e.g. deepseek-v4.1-flash-1214-uncensored:free. "
                              "It shows in the model picker (Ctrl+O) next to the others.", style=DIM))
            yield Input(placeholder="Model id", id="am-id")
            yield Static("", id="prov-status")
            with Horizontal(classes="btnrow"):
                yield Button("Test and add", id="am-save", classes="setbtn")
                yield Button("Cancel", id="am-cancel", classes="setbtn")

    def on_mount(self) -> None:
        self.query_one("#am-id", Input).focus()

    def _say(self, msg: str, bad: bool = True) -> None:
        self.query_one("#prov-status", Static).update(Text(msg, style=RED if bad else DIM))

    @on(Button.Pressed, "#am-cancel")
    def _cancel(self) -> None:
        self.dismiss(False)

    @on(Input.Changed, "#am-id")
    def _edited(self) -> None:
        if self.tested is not None:
            self.tested = None
            self.query_one("#am-save", Button).label = "Test and add"

    def _add(self, mid: str) -> None:
        eps = config.app_config().get("local_endpoints") or []
        e = eps[self.index]
        e["extra_models"] = [m for m in e.get("extra_models") or [] if m != mid] + [mid]
        config.set_app("local_endpoints", eps)
        self.app.notify(f"{mid} added to {e.get('name')}. Pick it with Ctrl+O.", timeout=5)
        self.dismiss(True)

    @on(Button.Pressed, "#am-save")
    @on(Input.Submitted, "#am-id")
    def _save(self) -> None:
        from . import local_model
        mid = self.query_one("#am-id", Input).value.strip()
        if not mid or any(c.isspace() for c in mid):
            return self._say("Type the model id, without spaces.")
        if mid == self.tested:
            return self._add(mid)

        async def go():
            self._say(f"Sending a test message to {mid}…", bad=False)
            err = await asyncio.to_thread(local_model.check_provider, self.ep.get("base_url") or "",
                                          local_model.endpoint_token(self.ep), mid)
            if not err:
                return self._add(mid)
            self.tested = mid
            self.query_one("#am-save", Button).label = "Save anyway"
            self._say(f"The test failed. {err}  Save anyway if you still want it in the picker.")
        self.run_worker(go(), exclusive=True, group="add-model")


class ProviderScreen(ModalScreen):
    """Add an API provider: URL, key, models. Saved only after a real test message works."""

    BINDINGS = [Binding("escape", "dismiss(False)", "Close", priority=True)]

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="prov-dlg"):
            yield Static(Text("Add an API provider", style=f"bold {FG}"), classes="dlg-title")
            yield Static(Text("The URL must speak Anthropic's /v1/messages (Anthropic, OpenRouter, DeepSeek, "
                              "Moonshot, z.ai, LiteLLM and most gateways do).", style=DIM))
            yield Input(placeholder="Name, e.g. OpenRouter", id="prov-name")
            yield Input(placeholder="URL, e.g. https://openrouter.ai/api", id="prov-url")
            yield Input(placeholder="API key", password=True, id="prov-key")
            yield Input(placeholder="Models (comma separated). Empty = every model it lists", id="prov-models")
            yield Input(placeholder="Context tokens if the provider doesn't say (default 32768)", id="prov-ctx")
            yield Static("", id="prov-status")
            with Horizontal(classes="btnrow"):
                yield Button("Test and save", id="prov-save", classes="setbtn")
                yield Button("Cancel", id="prov-cancel", classes="setbtn")

    def on_mount(self) -> None:
        self.query_one("#prov-name", Input).focus()

    def _say(self, msg: str, bad: bool = True) -> None:
        self.query_one("#prov-status", Static).update(Text(msg, style=RED if bad else DIM))

    @on(Button.Pressed, "#prov-cancel")
    def _cancel(self) -> None:
        self.dismiss(False)

    @on(Button.Pressed, "#prov-save")
    @on(Input.Submitted)
    def _save(self) -> None:
        from . import local_model
        v = {k: self.query_one(f"#prov-{k}", Input).value.strip() for k in ("name", "url", "key", "models", "ctx")}
        name = re.sub(r"[^\w\- .]", "", v["name"]).strip()
        url = v["url"].rstrip("/")
        if url.endswith("/v1/messages"):
            url = url[:-len("/v1/messages")]
        if not name or ":" in v["name"]:
            return self._say("Give it a name (no colons).")
        if not url.startswith(("http://", "https://")):
            return self._say("The URL starts with https:// (or http:// on your own network).")
        if v["ctx"] and not v["ctx"].isdigit():
            return self._say("Context is a number of tokens, e.g. 131072.")
        fixed = [m.strip() for m in v["models"].split(",") if m.strip()]

        async def go():
            self._say("Listing models…", bad=False)
            try:
                listed = [m for m, _ in await asyncio.to_thread(local_model.remote_models, url, v["key"])]
            except Exception as e:
                listed = []
                if not fixed:
                    return self._say(f"Couldn't list its models ({e}). Type a model id in Models.")
            first = (fixed or listed)[0] if (fixed or listed) else None
            if not first:
                return self._say("The provider listed no chat models. Type a model id in Models.")
            self._say(f"Sending a test message to {first}…", bad=False)
            err = await asyncio.to_thread(local_model.check_provider, url, v["key"], first)
            if err:
                return self._say(err)
            ep = {"name": name, "base_url": url}
            if fixed:
                ep["models"] = fixed
            if v["ctx"]:
                ep["context"] = int(v["ctx"])
            eps = [e for e in config.app_config().get("local_endpoints") or [] if e.get("name") != name]
            if v["key"]:
                local_model.save_key(name, v["key"])
            config.set_app("local_endpoints", eps + [ep])
            n = len(fixed or listed)
            self.app.notify(f"{name} added: {n} model{'s' if n != 1 else ''} in the picker (Ctrl+O).", timeout=5)
            self.dismiss(True)
        self.run_worker(go(), exclusive=True, group="prov")


class FileEditor(ModalScreen):
    """Edit a text/JSON file in place. Ctrl+S saves (validated, backed up), Esc closes."""

    BINDINGS = [Binding("ctrl+s", "save", "Save", priority=True),
                Binding("escape", "close", "Close", priority=True)]

    def __init__(self, path: Path, title: str, json_mode: bool = False):
        super().__init__()
        self.path, self.title_text, self.json_mode = Path(path), title, json_mode
        try:
            self.original = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            self.original = "{\n}\n" if json_mode else ""
        except Exception as e:
            self.original = ""
            self.load_err = str(e)
        self.saved = False
        self._warned = False

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog editor"):
            yield Static(Text.assemble((self.title_text, f"bold {FG}"), ("   " + str(self.path), FAINT)),
                         classes="dlg-title")
            ct = config.app_config().get("code_theme") or "monokai"
            ta = TextArea(self.original, id="editor", soft_wrap=not self.json_mode, show_line_numbers=True,
                          tab_behavior="indent", theme="dracula" if ct == "dracula" else "monokai" if ct == "monokai"
                          else "github_light" if ct in ("solarized-light", "gruvbox-light", "friendly", "vs")
                          else "vscode_dark")
            yield ta
            yield Static("", id="editor-status")
            yield Static(Text("Ctrl+S save · Esc close · a backup of the old file is kept as .cdcli-backup",
                              style=FAINT), classes="dlg-hint")

    def on_mount(self) -> None:
        self.query_one("#editor", TextArea).focus()
        if not self.path.exists():
            self._status(Text("New file: it is created when you save.", style=DIM))

    def _status(self, t: Text) -> None:
        self.query_one("#editor-status", Static).update(t)

    @on(TextArea.Changed, "#editor")
    def _changed(self) -> None:
        self._warned = False
        if self.json_mode:
            import json
            try:
                json.loads(self.query_one("#editor", TextArea).text or "{}")
                self._status(Text("✓ valid JSON", style=GREEN))
            except json.JSONDecodeError as e:
                self._status(Text(f"✗ line {e.lineno}, column {e.colno}: {e.msg}", style=ORANGE))

    def action_save(self) -> None:
        text = self.query_one("#editor", TextArea).text
        try:
            if self.json_mode:
                config.write_json_text(self.path, text)
            else:
                config.write_text_safe(self.path, text if text.endswith("\n") or not text else text + "\n")
        except Exception as e:
            self._status(Text(str(e), style=RED))
            return
        self.original = text
        self.saved = True
        self._status(Text(f"✓ Saved {self.path.name}", style=GREEN))
        self.notify(f"Saved {self.path.name}", timeout=2)

    def action_close(self) -> None:
        text = self.query_one("#editor", TextArea).text
        if text != self.original and not self._warned:
            self._warned = True
            self._status(Text("Unsaved changes: Ctrl+S to save, Esc again to discard.", style=ORANGE))
            return
        self.dismiss(self.saved)


class AccountMenu(ModalScreen):
    """The menu behind your name in the sidebar, as in the desktop app."""

    BINDINGS = [Binding("escape", "dismiss(None)", "Close")]
    ITEMS = [("settings", "⚙  Settings", "Ctrl+,  F2"), ("usage", "◔  Usage", ""), ("language", "◍  Language", ""),
             ("help", "?  Help", "F1"), ("feedback", "◌  Send feedback", ""), (None, "", ""),
             ("upgrade", "⇧  Upgrade plan", ""), ("apps", "▭  Get apps and extensions", ""),
             ("apikeys", "⚿  Get API keys", "↗"), (None, "", ""), ("switch", "⇄  Switch account", ""),
             ("logout", "⇥  Log out", "")]

    def __init__(self, email: str):
        super().__init__()
        self.email = email

    def compose(self) -> ComposeResult:
        with Vertical(id="acct-menu"):
            if self.email:
                yield Static(Text(self.email, style=DIM), classes="acct-email")
            ol = OptionList(id="acct-list")
            for key, label, hint in self.ITEMS:
                if key is None:
                    ol.add_option(None)
                    continue
                t = Text(label, style=FG)
                if hint:
                    pad = max(1, 34 - len(label) - len(hint))
                    t.append(" " * pad + hint, style=FAINT)
                ol.add_option(Option(t, id=key))
            yield ol

    def on_mount(self) -> None:
        self.query_one(OptionList).focus()

    @on(OptionList.OptionSelected)
    def chosen(self, ev: OptionList.OptionSelected) -> None:
        self.dismiss(ev.option.id)

    def on_click(self, ev) -> None:
        if ev.widget is self:
            self.dismiss(None)
