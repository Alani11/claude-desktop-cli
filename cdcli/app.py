"""Terminal version of the Claude desktop app's Code tab: browse sessions and chat for real."""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import time
import uuid
from typing import Callable

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.events import Click, Key, MouseDown
from textual.widget import Widget
from textual.widgets import Button, Input, OptionList, Static, TextArea
from textual.widgets.option_list import Option

from . import local_model
from . import catalog, config, desktop_mcp, extras, sources, transcript
from .settings_screen import AccountMenu, AddModelScreen, FileEditor, ProviderScreen, SettingsScreen, URLS
from .chat import ChatSession
from .fmt import (BG_ACTIVE, BG_CHIP, BORDER, CAT_COLORS, DIM, FAINT, FG, FG2, GREEN, ORANGE,
                  PERMISSION, RED, RULE, ago, bar, clock, lr, markdown_inline, model_name,
                  reset_text, tokens)
from .probe import PERM_FLAG, ClaudeProc, Probe
from .usage import Usage, fetch_usage
from .widgets import AttachScreen, Chip, Composer, NewChatScreen, PermissionCard, PickerScreen, PromptScreen, TextScreen

Line = tuple[Text, "str | None"]

LOCAL_EVERY = 5      # seconds: sessions, transcript, git
PROBE_EVERY = 20     # seconds: context breakdown + connector status
USAGE_EVERY = 60     # seconds: plan usage limits

FALLBACK_MODELS = [
    {"value": "default", "displayName": "Default (recommended)", "description": ""},
    {"value": "opus", "displayName": "Opus", "description": ""},
    {"value": "sonnet", "displayName": "Sonnet", "description": ""},
    {"value": "haiku", "displayName": "Haiku", "description": ""},
]
EFFORTS = [("low", "Low", "Fastest, least thinking"), ("medium", "Medium", "Balanced"),
           ("high", "High", "More thinking"), ("xhigh", "Extra high", "Even more thinking"),
           ("max", "Max", "Deepest thinking, slowest")]
PERM_MODES = [("default", "Ask permissions", "Ask before edits and commands"),
              ("acceptEdits", "Accept edits", "Edit files without asking; ask for commands"),
              ("plan", "Plan mode", "Explore and plan, no changes"),
              ("auto", "Auto mode", "Claude decides what is safe to run"),
              ("bypassPermissions", "Bypass permissions", "Never ask (risky)")]
LOCAL_CMDS = ("/new /settings /instructions /view /model /effort /permissions /stop /attach /paste /diff /open "
              "/terminal /skills /remote-control /refresh /usage /context /mcp /help /quit")
APP_CMDS = {"/settings", "/config", "/instructions", "/view", "/account"}
VIEWS = ("normal", "focus", "thinking", "verbose")
# Full-screen CLI commands: opened in their own console window running the real interactive claude.
CONSOLE_CMDS = {"/login", "/logout", "/doctor", "/status", "/hooks", "/agents", "/memory", "/plugin",
                "/plugins", "/ide", "/terminal-setup", "/install-github-app", "/theme", "/vim", "/keybindings",
                "/statusline", "/privacy-settings", "/upgrade", "/extra-usage", "/bug", "/feedback", "/output-style",
                "/add-dir", "/export", "/rewind", "/todos", "/bashes", "/tasks", "/release-notes", "/migrate-installer"}
MODALS = (PickerScreen, NewChatScreen, AttachScreen, TextScreen, FileEditor, AccountMenu, PromptScreen,
          ProviderScreen, AddModelScreen)
LOCAL_DESC = {
    "/new": "Start a new chat in a folder", "/settings": "Open Settings (Ctrl+, or F2)",
    "/config": "Open Settings (the CLI's own /config: Settings › Help)",
    "/instructions": "Edit your personal instructions (~/.claude/CLAUDE.md)",
    "/view": "Transcript view: normal | focus | thinking | verbose (Ctrl+Y cycles)",
    "/account": "Account menu", "/model": "Choose the model", "/effort": "Set thinking effort",
    "/permissions": "Set the permission mode", "/stop": "Stop Claude", "/attach": "Attach a file or image (path, or browse)",
    "/paste": "Attach the image on the clipboard", "/diff": "Show changed files", "/open": "Open a file, folder or URL",
    "/terminal": "Open this chat in the interactive CLI", "/skills": "List all skills",
    "/remote-control": "Turn Remote Control on/off for this chat", "/resume": "Open another chat",
    "/local": "Pick a local model on this PC (colibri, LM Studio, Ollama…) and continue the chat on it",
    "/claude": "Continue this chat on Claude again (/claude opus|sonnet|haiku)",
    "/refresh": "Reload everything", "/usage": "Plan usage", "/context": "Context breakdown",
    "/mcp": "Show all connectors", "/help": "Keys and commands", "/quit": "Quit",
}


class LineView(Widget):
    """Renders lines produced by a builder(width); each line may carry a click action."""

    DEFAULT_CSS = "LineView { height: auto; width: 1fr; }"

    def __init__(self, builder: Callable[[int], list[Line]], **kw):
        super().__init__(**kw)
        self.builder = builder
        self._actions: list[str | None] = []

    def _build(self, width: int) -> list[Line]:
        try:
            return self.builder(max(width, 10))
        except Exception as e:  # never crash the UI on a data glitch
            return [(Text(f"render error: {type(e).__name__}: {e}", style=RED), None)]

    def get_content_height(self, container, viewport, width: int) -> int:
        return max(1, len(self._build(width)))

    def render(self):
        lines = self._build(self.content_size.width)
        self._actions = [a for _, a in lines]
        return Text("\n").join([t for t, _ in lines]) if lines else Text("")

    def on_click(self, event: Click) -> None:
        off = event.get_content_offset(self)
        if off is None:
            return
        if 0 <= off.y < len(self._actions) and self._actions[off.y]:
            self.app.handle_action(self._actions[off.y])  # type: ignore[attr-defined]


class ToolRow(Static):
    """Collapsed tool-call group, click to expand like the desktop app."""

    def __init__(self, tools: list[dict], expanded: bool = False):
        self.tools = tools
        self.expanded = expanded
        super().__init__(self._content(), classes="toolrow")

    def _content(self) -> Text:
        t = Text()
        for seg, hi in transcript.summarize_tools(self.tools):
            t.append(seg, style=FG2 if hi else DIM)
        t.append("  ⌄" if self.expanded else "  ›", style=DIM)
        if self.expanded:
            for tool in self.tools:
                t.append("\n  " + transcript.tool_detail(tool), style=FAINT)
                d = extras.tool_diff(tool.get("name", ""), tool.get("input") or {})
                if d is not None and d.plain.strip():
                    t.append("\n")
                    t.append_text(Text("\n").join(Text("    ") + ln for ln in d.split("\n")))
                    t.append("\n")
        return t

    def on_click(self) -> None:
        self.expanded = not self.expanded
        self.update(self._content())


def item_widget(it: transcript.Item, view: str = "normal") -> Widget | None:
    """One transcript item; `view` is normal | focus (no tools) | thinking (+reasoning) | verbose (all open)."""
    if it.kind == "assistant":
        return Static(markdown_inline(it.text), classes="prose")
    if it.kind == "thinking":
        if view not in ("thinking", "verbose"):
            return None
        return Static(Text("✻ Thinking\n", style=f"italic {DIM}") + Text(it.text.strip()[:4000], style=f"italic {FAINT}"),
                      classes="prose thinking")
    if it.kind == "tools":
        if view == "focus":
            return None
        return ToolRow(it.tools, expanded=view == "verbose")
    text = it.text if len(it.text) < 1200 else it.text[:1200] + " …"
    return Container(Static(Text(text, style=FG), classes="bubble"), classes="userwrap")


class DesktopApp(App):
    CSS_PATH = "app.tcss"
    TITLE = "Claude"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("ctrl+q", "quit", "Quit", priority=True),
        Binding("ctrl+n", "new_chat", "New chat", priority=True),
        Binding("ctrl+o", "pick('model')", "Model", priority=True),
        Binding("ctrl+e", "pick('effort')", "Effort", priority=True),
        Binding("ctrl+p", "pick('perm')", "Permissions", priority=True),
        Binding("ctrl+r", "refresh", "Refresh", priority=True),
        Binding("ctrl+u", "attach", "Attach file", priority=True),
        Binding("alt+v", "paste_image", "Paste image", priority=True),
        Binding("ctrl+v", "paste_clipboard", "Paste", priority=True),
        Binding("ctrl+t", "terminal", "Open in terminal", priority=True),
        Binding("ctrl+d", "diff", "Changes", priority=True),
        Binding("ctrl+comma,f2", "settings", "Settings", priority=True),
        Binding("ctrl+b", "toggle_panel", "Right panel", priority=True),
        Binding("ctrl+y", "cycle_view", "Transcript view", priority=True),
        Binding("ctrl+k", "search", "Find chat", priority=True),
        Binding("ctrl+up", "move(-1)", "Prev session", priority=True),
        Binding("ctrl+down", "move(1)", "Next session", priority=True),
        Binding("up,k", "move(-1)", "Prev session"),
        Binding("down,j", "move(1)", "Next session"),
        Binding("pageup", "scroll_tx(-1)", "Scroll up", priority=True),
        Binding("pagedown", "scroll_tx(1)", "Scroll down", priority=True),
        Binding("end,G", "tx_end", "Bottom"),
        Binding("escape", "escape", "Stop / blur", show=False, priority=True),
        Binding("y", "perm('allow')", "Allow", show=False),
        Binding("n", "perm('deny')", "Deny", show=False),
        Binding("a", "key_a", "Always allow / agents", show=False),
        Binding("q", "quit_key", "Quit"),
        Binding("r", "refresh", "Refresh"),
        Binding("m", "handle_action('toggle:memory')", "Memory files"),
        Binding("s", "handle_action('toggle:more')", "Show more"),
        Binding("i", "focus_prompt", "Type"),
        Binding("question_mark,f1", "help", "Help"),
    ]

    def __init__(self, use_probe: bool = True):
        super().__init__()
        self.use_probe = use_probe
        self.ident = sources.identity()
        self.sessions: list[sources.Session] = []
        self.sessions_err: str | None = None
        self.order: list[sources.Session] = []
        self.active: sources.Session | None = None
        self.tx: transcript.Transcript | None = None
        self.tx_path = None
        self.tx_err: str | None = None
        self.branch: tuple[str | None, str] = (None, "")
        self.remote: tuple[bool | None, str] = (None, "")
        self.usage: Usage | None = None
        self.probe: Probe | ChatSession | None = None
        self.ctx: dict | None = None
        self.ctx_at = 0.0
        self.ctx_err: str | None = "starting claude CLI probe…" if use_probe else "probe disabled (--no-probe)"
        self.mcp: list[dict] | None = None
        self.mcp_err: str | None = "waiting for claude CLI…" if use_probe else "probe disabled (--no-probe)"
        self.show = {"memory": False, "agents": False, "more": False}
        self._probe_lock = asyncio.Lock()
        self._probe_for: str | None = None
        self._selected_id: str | None = None
        # interactive chat
        self.chats: dict[str, ChatSession] = {}
        self.models: list[dict] = []
        self.starting: set[str] = set()
        self._last_delta = 0.0
        self._delta_timer = None
        self._rendered_perms: list[str] = []
        self.attachments: list[dict] = []
        self.changes: dict | None = None
        self.changes_err: str | None = None
        self.skills: list[dict] | None = None
        self.rc_procs: dict[str, object] = {}
        self.desktop_mcp: list[str] = []
        self.slash: list[dict] = []
        self.cmd_meta: dict[str, tuple[str, str]] = {}
        self.cfg = config.app_config()
        self._last_active = self._use_start = time.monotonic()
        self._limit_day = ""
        self.view: str = self.cfg.get("transcript_view") if self.cfg.get("transcript_view") in VIEWS else "normal"
        self.unseen: set[str] = set(sources.load_store().get("unseen") or [])  # finished while you were elsewhere
        self.panel_hidden_by_width = False
        if sources.DEMO:          # sample context + connectors so the tour shows every panel
            self.ctx_at = time.time()
            self.ctx = {"maxTokens": 200000, "totalTokens": 61400, "percentage": 31, "categories": [
                {"name": "Messages", "tokens": 28400}, {"name": "System tools", "tokens": 14100},
                {"name": "System prompt", "tokens": 6200}, {"name": "Skills", "tokens": 3900},
                {"name": "Memory files", "tokens": 1800}, {"name": "Custom agents", "tokens": 700},
                {"name": "Autocompact buffer", "tokens": 6300, "kind": "buffer"},
                {"name": "Free space", "tokens": 138600, "kind": "free"}],
                "memoryFiles": [{"path": "~/.claude/CLAUDE.md", "type": "User", "tokens": 1200},
                                {"path": "CLAUDE.md", "type": "Project", "tokens": 600}],
                "agents": [{"agentType": "code-reviewer", "tokens": 400}, {"agentType": "test-writer", "tokens": 300}]}
            self.mcp = [{"name": "github", "status": "connected", "tools": [{}] * 26},
                        {"name": "claude.ai Linear", "status": "connected", "tools": [{}] * 12},
                        {"name": "playwright", "status": "connected", "tools": [{}] * 21},
                        {"name": "claude.ai Figma", "status": "needs-auth"}]
            self.ctx_err = self.mcp_err = None

    # ------------------------------------------------------------------ layout
    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static(Text("  ☰   ▯   ‹   ›            ⌕   ", style=DIM) + Text(" </> ", style=f"{FG} on {BG_ACTIVE}"), id="tb-left")
            yield Static("", id="tb-title")
            yield Static(Text("? help   ^N new chat   ^Q quit ", style=DIM), id="tb-right")
        with Horizontal(id="main"):
            with Vertical(id="sidebar"):
                yield LineView(self.build_nav, id="nav")
                with VerticalScroll(id="sessions"):
                    yield LineView(self.build_sessions, id="sessionlist")
                yield LineView(self.build_account, id="account")
            with Vertical(id="center"):
                with VerticalScroll(id="transcript"):
                    yield Vertical(id="txinner")
                    yield Vertical(id="live")
                yield OptionList(id="slashpop")
                yield Static("", id="attachbar")
                with Horizontal(id="composer"):
                    yield Chip("attach", id="plus")
                    yield Composer(placeholder="Reply to Claude…   (/ for commands · Shift+Enter new line)", id="prompt")
                    yield Static("↑", id="send")
                with Horizontal(id="statusline"):
                    yield Chip("pick:model", id="chip-model", classes="chip")
                    yield Chip("pick:effort", id="chip-effort", classes="chip")
                    yield Chip("pick:perm", id="chip-perm", classes="chip")
                    yield Chip("stop", id="chip-state", classes="chip state")
            with VerticalScroll(id="right"):
                yield LineView(self.build_env, id="env", classes="section")
                yield LineView(self.build_changes, id="changes", classes="section")
                yield LineView(self.build_preview, id="preview", classes="section")
                yield LineView(self.build_context, id="context", classes="section")
                yield LineView(self.build_connectors, id="connectors", classes="section")
                yield LineView(self.build_skills, id="skills", classes="section")
                yield LineView(self.build_usage, id="usage", classes="section last")

    def on_mount(self) -> None:
        try:
            path, names = desktop_mcp.build()
            if path:
                ClaudeProc.extra_args = ["--mcp-config", str(path)]
                self.desktop_mcp = names
        except Exception as e:
            self.notify(f"Desktop connectors not loaded: {e}", severity="warning")
        self.query_one("#plus", Chip).update(Text("+", style=FG2))
        for w in self.query(VerticalScroll):
            w.can_focus = False
        self.call_after_refresh(self.action_focus_prompt)
        self.refresh_local(first=True)
        self.refresh_usage()
        self.set_interval(LOCAL_EVERY, self.refresh_local)
        self.set_interval(USAGE_EVERY, self.refresh_usage)
        if self.use_probe:
            self.set_interval(PROBE_EVERY, self.refresh_probe)
        self.set_interval(1, lambda: self.query_one("#context", LineView).refresh(layout=False))
        self.set_interval(60, self.wellbeing_tick)
        self.apply_app_config()
        if config.quiet_now():
            self.notify("It's within your quiet hours (Settings › Wellbeing). Alerts are muted.", timeout=6)

    # ------------------------------------------------------ notifications & wellbeing
    async def on_event(self, event) -> None:
        if isinstance(event, (Key, MouseDown)):
            now = time.monotonic()
            if now - self._last_active > 600:        # back after 10+ min away: that was a break
                self._use_start = now
            self._last_active = now
        await super().on_event(event)

    def alert(self, title: str, body: str) -> None:
        """Bell and/or desktop toast for a background chat, unless it's quiet hours."""
        if config.quiet_now():
            return
        if self.cfg.get("notify_bell"):
            self.bell()
        if self.cfg.get("notify_desktop"):
            extras.toast(title, body)

    def wellbeing_tick(self) -> None:
        now = time.monotonic()
        if now - self._last_active > 120:             # away: don't count
            return
        c = self.cfg
        brk = int(c.get("break_minutes") or 0)
        if brk and now - self._use_start >= brk * 60:
            self._use_start = now
            self.notify(f"You've been at it for {brk} minutes. A short break helps: stretch, water, look away.",
                        title="Break reminder", timeout=20)
            if not config.quiet_now() and c.get("notify_desktop"):
                extras.toast("Break reminder", f"{brk} minutes of focus. Time for a short break.")
        day = time.strftime("%Y-%m-%d")
        used = config.add_usage_minute(day)
        lim = int(c.get("daily_limit_minutes") or 0)
        if lim and used >= lim and self._limit_day != day:
            self._limit_day = day
            self.notify(f"You've reached today's time limit ({lim // 60}h{lim % 60:02d}). You can keep going; "
                        "change it in Settings › Wellbeing.", title="Time limit", severity="warning", timeout=30)

    # ------------------------------------------------------------- settings
    def apply_app_config(self, rerender: bool = False, reload_sessions: bool = False) -> None:
        """Re-read the dashboard's own preferences and apply them live."""
        self.cfg = config.app_config()
        v = self.cfg.get("transcript_view")
        if v in VIEWS and v != self.view:
            self.view, rerender = v, True
        self._layout()
        if rerender:
            self.render_transcript()
        if reload_sessions:
            self.refresh_local()
        self.repaint()

    def settings_closed(self) -> None:
        self.ident = sources.identity()
        self.apply_app_config()
        self.cmd_meta = {}
        self.action_focus_prompt()

    def _layout(self, width: int | None = None) -> None:
        w = width or self.size.width
        try:
            self.query_one("#right").display = bool(self.cfg.get("show_right_panel")) and w >= 130
            self.query_one("#sidebar").display = w >= 90
            self.query_one("#tb-left").display = w >= 90
        except Exception:
            pass

    def on_resize(self, ev) -> None:
        self._layout(ev.size.width)

    def action_settings(self, start: str = "setup") -> None:
        if isinstance(self.screen, SettingsScreen):
            return
        if isinstance(self.screen, MODALS):
            self.screen.dismiss(None)
        self.push_screen(SettingsScreen(self.active.cwd if self.active else None, start))

    def action_toggle_panel(self) -> None:
        if self.size.width < 130 and not self.query_one("#right").display:
            self.notify("The window is too narrow for the right panel; widen it or zoom out.", timeout=4)
            return
        config.set_app("show_right_panel", not self.cfg.get("show_right_panel"))
        self.apply_app_config()

    def action_cycle_view(self) -> None:
        nxt = VIEWS[(VIEWS.index(self.view) + 1) % len(VIEWS)]
        config.set_app("transcript_view", nxt)
        self.apply_app_config(rerender=True)
        self.notify(f"Transcript view: {nxt.capitalize()}", timeout=2)

    def action_account(self) -> None:
        email = config.account().get("email") or (self.ident.display_name or "")

        def done(v):
            if not v:
                return
            if v == "settings":
                self.action_settings()
            elif v == "usage":
                self.handle_action("usage:show")
            elif v == "language":
                self.action_settings("code")
            elif v == "help":
                self.action_help()
            elif v == "feedback":
                self.handle_action(f"open:{URLS['issues']}")
            elif v in URLS:
                self.handle_action(f"open:{URLS[v]}")
            elif v == "logout":
                self.auth_logout()
            elif v == "switch":
                self.switch_account()
        self.push_screen(AccountMenu(email), done)

    # ------------------------------------------------------------- accounts
    def auth_login(self, method: str = "claudeai") -> None:
        """Sign in (or into another account) with `claude auth login` in a terminal window."""
        if sources.DEMO:
            self.notify("Demo mode: accounts are not touched.", timeout=4)
            return
        if extras.open_console(["auth", "login", f"--{method}"], os.getcwd(), title="Claude login") is None:
            self.notify("claude CLI not found on PATH", severity="error")
        else:
            self.notify("Finish signing in in the new window, then press Refresh in Settings › Account.", timeout=8)

    def auth_logout(self) -> None:
        if sources.DEMO:
            self.notify("Demo mode: accounts are not touched.", timeout=4)
            return
        who = config.account().get("email") or "this account"

        def go(v):
            if v != "yes":
                return
            async def run():
                exe = shutil.which("claude")
                if not exe:
                    self.notify("claude CLI not found on PATH", severity="error")
                    return
                r = await asyncio.to_thread(subprocess.run, [exe, "auth", "logout"], capture_output=True, text=True,
                                            timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                ok = r.returncode == 0
                self.notify("Logged out." if ok else f"Logout failed: {(r.stderr or r.stdout).strip()[:200]}",
                            severity="information" if ok else "error", timeout=6)
                self.ident = sources.identity()
                self.repaint()
            self.run_worker(run(), group="auth", exclusive=True)
        self.push_screen(PickerScreen(f"Log out of {who}?", [
            ("no", "Cancel", ""), ("yes", "Log out", "Chats stay on disk. Sign in again any time.")], "no"), go)

    def switch_account(self) -> None:
        """Pick an account profile (each has its own login, settings and chats) or add one."""
        cur = config.app_config().get("profile") or "default"
        opts = [(n, n, d) for n, d in config.profiles().items()]
        opts.append(("__new__", "+ Add another account…", "Creates a profile, then opens the login window"))
        self.push_screen(PickerScreen("Switch account", opts, cur), self._profile_chosen)

    def _profile_chosen(self, v: str | None) -> None:
        if not v:
            return
        if v == "__new__":
            self.push_screen(PromptScreen("New account profile", "Name, e.g. work"), self._add_profile)
            return
        if v == (config.app_config().get("profile") or "default"):
            return
        if os.environ.get("CLAUDE_CONFIG_DIR") and not os.environ.get("CDCLI_PROFILE_SET"):
            self.notify("CLAUDE_CONFIG_DIR is set in your environment, so it decides the account. "
                        "Unset it to use profiles.", severity="warning", timeout=10)
            return
        config.set_app("profile", v)
        if any(c.running for c in self.chats.values()):
            self.notify(f"Profile {v} is used from the next start (a chat is still running).", timeout=8)
            return
        self.exit("restart")

    def _add_profile(self, name: str | None) -> None:
        if not name:
            return
        try:
            d = config.add_profile(name)
        except config.ConfigError as e:
            self.notify(str(e), severity="error")
            return
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(d))
        exe = shutil.which("claude")
        if exe:
            extras.open_console(["auth", "login"], os.getcwd(), title=f"Claude login ({d.name})", env=env)
        self.notify(f"Profile {d.name} created. Sign in in the new window, then Switch account → {d.name}.",
                    timeout=10)

    # ------------------------------------------------------------- helpers
    def chat_for(self, s: sources.Session | None) -> ChatSession | None:
        return self.chats.get(s.id) if s else None

    def active_chat(self) -> ChatSession | None:
        return self.chat_for(self.active)

    def running(self, s: sources.Session | None = None) -> bool:
        c = self.chat_for(s or self.active)
        return bool(c and c.running)

    def model_label(self, m: str | None) -> str:
        if local_model.is_local(m):
            return local_model.label(m)
        if not m or m == "default":
            d = next((x for x in self.models if x.get("value") == "default"), None)
            return "Default" + (f" ({model_name(d.get('resolvedModel'))})" if d and d.get("resolvedModel") else "")
        hit = next((x for x in self.models if x.get("value") == m), None)
        if hit:
            return hit.get("displayName") or m
        return model_name(m) if m.startswith("claude-") else m.capitalize()

    def _capture_models(self, info: dict) -> None:
        if info.get("models"):
            self.models = info["models"]
        cmds = info.get("commands") or []
        if cmds and len(cmds) != len(self.slash):
            self.slash = [c for c in cmds if c.get("name")]
            self._build_cmd_meta()

    # ---- slash-command popup ---------------------------------------------------
    def _build_cmd_meta(self) -> None:
        meta: dict[str, tuple[str, str]] = {}
        for name, desc in LOCAL_DESC.items():
            if name == "/claude" and not local_model.installed():
                continue
            meta[name] = (desc, "app")
        for name in sorted(CONSOLE_CMDS):
            meta.setdefault(name, ("Opens the interactive CLI in a new window", "terminal"))
        for c in self.slash:
            n = "/" + c["name"]
            d = (c.get("description") or "").strip()
            if c.get("argumentHint"):
                d = f"{c['argumentHint']}  {d}"
            src = "skill" if "(user)" in d or ":" in c["name"] or "skill" in d.lower() else "command"
            meta.setdefault(n, (d.replace(" (user)", ""), src))
        try:   # skills on disk: the list is complete before Claude starts, and for every chat
            for c in catalog.scan(self.active.cwd if self.active else None):
                d = c.get("description") or ""
                if c.get("argumentHint"):
                    d = f"{c['argumentHint']}  {d}"
                meta.setdefault("/" + c["name"], (d, c["kind"] if c["source"] != "plugin" else "plugin " + c["kind"]))
        except Exception:
            pass
        self.cmd_meta = meta
        self._meta_at = time.time()

    def slash_visible(self) -> bool:
        try:
            return self.query_one("#slashpop", OptionList).display
        except Exception:
            return False

    def _slash_at_cursor(self) -> tuple[int, int, str] | None:
        """(row, start col, token) of the `/word` being typed, anywhere in the box."""
        comp = self.query_one("#prompt", Composer)
        row, col = comp.cursor_location
        try:
            line = comp.document.get_line(row)
        except Exception:
            return None
        hit = catalog.slash_token(line, col)
        return (row, hit[0], hit[1]) if hit else None

    def _slash_update(self, text: str) -> None:
        pop = self.query_one("#slashpop", OptionList)
        tok = self._slash_at_cursor()
        if not tok:
            pop.display = False
            return
        q = tok[2][1:].lower()
        if not self.cmd_meta or time.time() - getattr(self, "_meta_at", 0) > 30:
            self._build_cmd_meta()
        names = list(self.cmd_meta)
        whole = self.query_one("#prompt", Composer).text.strip() == tok[2]
        starts = [n for n in names if n[1:].lower().startswith(q)]
        parts = [n for n in names if n not in starts and q in n.lower()]
        # searching descriptions only for a lone command: mid-message, "/tmp" or "/api" is usually a path
        desc = [n for n in names if whole and n not in starts and n not in parts and q and q in self.cmd_meta[n][0].lower()]
        if not whole and not starts:
            parts = [n for n in parts if len(q) >= 3]
        hits = sorted(starts, key=lambda n: (len(n), n)) + sorted(parts) + sorted(desc)
        pop.clear_options()
        if not hits:
            pop.display = False
            return
        width = (pop.size.width or self.query_one("#composer").size.width or 100) - 4
        for n in hits:
            d, src = self.cmd_meta[n]
            room = max(0, width - len(n) - len(src) - 6)
            d = " ".join(d.split())
            d = d if len(d) <= room else d[:max(room - 1, 0)] + "…"
            t = Text.assemble((n, f"bold {FG}"), ("  ", ""), (f"[{src}] ", FAINT), (d, DIM))
            t.no_wrap = True
            t.overflow = "ellipsis"
            pop.add_option(Option(t, id=n))
        pop.highlighted = 0
        pop.display = True
        count = len(hits)
        pop.border_subtitle = f"{count} match{'es' if count != 1 else ''} · ↑↓ scroll · Tab insert · Enter run · Esc close"

    def slash_move(self, d: int) -> None:
        pop = self.query_one("#slashpop", OptionList)
        n = pop.option_count
        if n:
            pop.highlighted = ((pop.highlighted or 0) + d) % n

    def _insert_slash(self, name: str) -> None:
        """Replace only the `/word` under the cursor; earlier skills in the message stay."""
        comp = self.query_one("#prompt", Composer)
        tok = self._slash_at_cursor()
        if tok:
            row, start, word = tok
            comp.replace(name + " ", (row, start), (row, start + len(word)))
        else:
            comp.insert(name + " ")
        comp.focus()

    def slash_accept(self, send: bool = False) -> None:
        pop = self.query_one("#slashpop", OptionList)
        if pop.highlighted is None:
            return
        name = pop.get_option_at_index(pop.highlighted).id or ""
        comp = self.query_one("#prompt", Composer)
        tok = self._slash_at_cursor()
        only = comp.text.strip() == (tok[2] if tok else "")       # the command is the whole message
        already = comp.text.strip() == name
        pop.display = False
        if send and only and (already or name in LOCAL_DESC or name in CONSOLE_CMDS or name in APP_CMDS):
            comp.value = name
            self.submitted(Composer.Submitted(comp, name))
            return
        typed = (tok[2] if tok else "").lower()
        if send and (typed == name.lower() or not name.lower().startswith(typed)):
            # Enter on a finished word, or on something that isn't a command prefix (a path): just send
            self.submitted(Composer.Submitted(comp, comp.text))
            return
        self._insert_slash(name)

    @on(OptionList.OptionSelected, "#slashpop")
    def _slash_clicked(self, ev: OptionList.OptionSelected) -> None:
        ev.stop()
        ev.option_list.display = False
        self._insert_slash(ev.option.id or "")

    @on(TextArea.Changed, "#prompt")
    def _prompt_changed(self, ev: TextArea.Changed) -> None:
        self._slash_update(ev.text_area.text)

    @on(TextArea.SelectionChanged, "#prompt")
    def _prompt_moved(self, ev: TextArea.SelectionChanged) -> None:
        if self.slash_visible() or "/" in ev.text_area.text:
            self._slash_update(ev.text_area.text)

    # ------------------------------------------------------------- data flow
    @work(thread=True, exclusive=True, group="local")
    def refresh_local(self, first: bool = False, force_tx: bool = False) -> None:
        self.ident = sources.identity()
        sessions, err = sources.load_sessions(self.ident)
        prev_id = self._selected_id or (self.active.id if self.active else None)
        active = next((s for s in sessions if s.id == prev_id), None)
        if active is None and sessions and not prev_id:
            active = max(sessions, key=lambda s: s.last_focused or s.last_activity)
        elif active is None and self.active and self.active.local:
            active = self.active            # brand-new chat not flushed to the store yet
            sessions.append(active)
        tx, tx_path, tx_err = self.tx, self.tx_path, None
        if active:
            chat = self.chats.get(active.id)
            path = sources.find_transcript(active.cli_session_id)
            same = self.active is not None and self.active.id == active.id
            if path is None:
                tx = None
                if not (active.local or chat):
                    tx_err = "transcript not found in ~/.claude/projects"
            elif chat and chat.running and same and not force_tx and self.tx is not None:
                pass  # mid-turn: the live view is authoritative, keep the pre-turn snapshot
            elif force_tx or path != self.tx_path or self.tx is None or path.stat().st_mtime != self.tx.mtime or not same:
                try:
                    end = getattr(chat, "base_size", None) if chat and chat.running else None
                    tx = transcript.parse(path, end=end)
                except Exception as e:
                    tx, tx_err = None, f"transcript unreadable ({type(e).__name__})"
            tx_path = path
            branch = sources.git_branch(active.cwd)
        else:
            tx, branch = None, (None, "no session")
        remote = sources.remote_control_enabled()
        try:   # keep the skill list warm off the UI thread so "/" opens instantly
            catalog.scan(active.cwd if active else None)
            if active and local_model.is_local(active.model):
                local_model.models()             # refresh the local-model cache off the UI thread
        except Exception:
            pass
        self.call_from_thread(self._apply_local, sessions, err, active, tx, tx_path, tx_err, branch, remote, first)

    def _apply_local(self, sessions, err, active, tx, tx_path, tx_err, branch, remote, first):
        if self._selected_id and active and active.id != self._selected_id and any(s.id == self._selected_id for s in sessions):
            return  # stale worker from before the user picked another session
        if self._selected_id and active is None:
            active = self.active
        changed_session = (self.active.id if self.active else None) != (active.id if active else None)
        tx_changed = tx is not self.tx
        self.sessions, self.sessions_err, self.active = sessions, err, active
        self.tx, self.tx_path, self.tx_err, self.branch, self.remote = tx, tx_path, tx_err, branch, remote
        self.order = self._ordered()
        if tx_changed or changed_session or first:
            self.render_transcript()
        self.update_title()
        self.repaint()
        if self.use_probe and active and self._probe_for != active.id:
            self.restart_probe()
        elif (self.use_probe and isinstance(self.probe, Probe) and tx and tx.mtime > self.probe.started_at + 30
              and not self.chat_for(active)):
            self.restart_probe()  # transcript grew: resume a fresh probe so Messages is current

    def update_title(self) -> None:
        a = self.active
        t = Text("  " + (a.title if a else "No session") + "  ", style=FG) + Text("⌄", style=DIM)
        if a and self.running(a):
            t.append("   ● working", style=ORANGE)
        self.query_one("#tb-title", Static).update(t)

    @work(thread=True, exclusive=True, group="usage")
    def refresh_usage(self) -> None:
        u = fetch_usage()
        if u.error and self.usage and not self.usage.error:
            self.usage.error = u.error + " (showing last good data)"
            u = self.usage
        self.call_from_thread(self._set_usage, u)

    def _set_usage(self, u: Usage) -> None:
        self.usage = u
        self.repaint()

    @work(exclusive=True, group="probe")
    async def restart_probe(self) -> None:
        async with self._probe_lock:
            if isinstance(self.probe, Probe):
                self.probe.stop()
            self.probe = None
            s = self.active
            self._probe_for = s.id if s else None
            c = self.chat_for(s)
            if c and c.alive:              # the live chat process answers context/MCP queries
                self.probe = c
            else:
                if not s or not s.cli_session_id or sources.find_transcript(s.cli_session_id) is None:
                    self.ctx, self.mcp = None, None
                    self.ctx_err = "shown once the chat has started" if s and s.local else "no Claude Code session id for this desktop session"
                    self.mcp_err = self.ctx_err
                    self.repaint()
                    return
                self.ctx_err = self.ctx_err if self.ctx else "starting claude CLI probe…"
                self.repaint()
                p = Probe(s.cli_session_id, s.cwd, s.model if s.model != "default" and not local_model.is_local(s.model) else None)
                await p.start()
                if self.active is not s or self.chat_for(s):
                    p.stop()
                    return
                self.probe = p
                self._capture_models(p.init_info)
                if p.error:
                    self.ctx_err = self.mcp_err = p.error
                    self.repaint()
                    return
        await self._query_probe(wait_mcp=True)

    async def _query_probe(self, wait_mcp: bool = False) -> None:
        p = self.probe
        if not p or not p.alive:
            return
        try:
            self._set_ctx(await p.request("get_context_usage", timeout=60))
        except Exception as e:
            self.ctx_err = f"get_context_usage failed ({e})"
        deadline = time.time() + (45 if wait_mcp else 0)
        while True:
            try:
                st = await p.request("mcp_status", timeout=30)
                self.mcp, self.mcp_err = st.get("mcpServers") or [], None
            except Exception as e:
                self.mcp_err = f"mcp_status failed ({e})"
                break
            self.repaint()
            if not any(s.get("status") == "pending" for s in self.mcp) or time.time() > deadline:
                break
            await asyncio.sleep(2)
        if wait_mcp:
            try:
                self._set_ctx(await p.request("get_context_usage", timeout=60))
            except Exception:
                pass
        await self._query_extras(p)
        self.repaint()

    async def _query_extras(self, p) -> None:
        try:
            d = await p.request("get_workspace_diff", timeout=30)
            self.changes = d.get("diff")
            self.changes_err = None if self.changes else {"no-repository": "not a git repository"}.get(
                d.get("noDiffReason"), d.get("noDiffReason") or "no changes")
        except Exception as e:
            self.changes, self.changes_err = None, f"unavailable ({e})"
        try:
            self.skills = (await p.request("get_skills_dialog", timeout=30)).get("skills") or []
        except Exception:
            pass

    def _set_ctx(self, ctx: dict) -> None:
        self.ctx, self.ctx_at, self.ctx_err = ctx, time.time(), None
        self.repaint()

    @work(exclusive=True, group="probe-q")
    async def refresh_probe(self) -> None:
        if self.probe and self.probe.alive:
            await self._query_probe()
        elif self.active and not (self.probe and self.probe.error and "not found" in self.probe.error):
            self.restart_probe()

    def repaint(self) -> None:
        for w in self.query(LineView):
            w.refresh(layout=True)
        self.update_status()

    # ------------------------------------------------------------ transcript
    def _scroll_end(self, force: bool = False) -> None:
        sc = self.query_one("#transcript", VerticalScroll)
        if force or sc.scroll_y >= sc.max_scroll_y - 4:
            self.call_after_refresh(lambda: sc.scroll_end(animate=False))

    def render_transcript(self) -> None:
        inner = self.query_one("#txinner", Vertical)
        inner.remove_children()
        widgets: list[Widget] = []
        chat = self.active_chat()
        if chat and not chat.running:
            chat.live.clear()      # the transcript on disk now holds the finished turn
        if self.tx_err:
            widgets.append(Static(Text(f"Transcript unavailable: {self.tx_err}", style=RED), classes="prose"))
        elif self.tx and self.tx.items:
            if self.tx.truncated:
                widgets.append(Static(Text("· earlier messages not shown ·", style=FAINT), classes="note"))
            widgets += [w for w in (item_widget(it, self.view) for it in self.tx.items) if w is not None]
        elif self.active and not (chat and chat.live):
            s = self.active
            widgets.append(Static(Text.assemble(("\n\n✻  What should we work on?\n\n", f"bold {FG}"),
                                                (f"Folder: {s.cwd}\n", DIM),
                                                ("Type a message below and press Enter.", FAINT)), classes="note"))
        elif not self.active:
            widgets.append(Static(Text.assemble((self.sessions_err or "No sessions yet.", DIM),
                                                ("\nPress Ctrl+N to start a new chat.", FG2)), classes="prose"))
        inner.mount_all(widgets)
        self.render_live()
        self._scroll_end(force=True)

    def render_live(self) -> None:
        live = self.query_one("#live", Vertical)
        live.remove_children()
        chat = self.active_chat()
        self._rendered_perms = []
        if not chat:
            return
        widgets: list[Widget] = [w for w in (item_widget(it, self.view) for it in chat.live) if w is not None]
        if chat.stream_text:
            widgets.append(Static(markdown_inline(chat.stream_text), classes="prose streaming"))
        elif chat.running and not chat.perms:
            widgets.append(Static(Text("✻ " + ("Thinking…" if chat.thinking else "Working…"), style=ORANGE),
                                  classes="prose working"))
        if chat.last_error and not chat.running:
            widgets.append(Static(Text(f"⚠ {chat.last_error}", style=RED), classes="prose"))
        for p in chat.perms:
            widgets.append(PermissionCard(chat, p))
            self._rendered_perms.append(p.get("request_id"))
        live.mount_all(widgets)
        if chat.perms:
            def focus_card():
                cards = [c for c in self.query(PermissionCard) if c.is_attached and c.perm in chat.perms]
                if cards:
                    btns = list(cards[0].query(Button))
                    if btns:
                        btns[0].focus()
            self.call_after_refresh(focus_card)
        self._scroll_end(force=bool(chat.perms))

    def _update_stream(self) -> None:
        self._delta_timer = None
        chat = self.active_chat()
        if not chat:
            return
        try:
            w = self.query_one("#live", Vertical).query(".streaming").last()
        except Exception:
            self.render_live()
            return
        w.update(markdown_inline(chat.stream_text))
        self._scroll_end()

    # ---------------------------------------------------------- chat events
    def _chat_update(self, chat: ChatSession, ev: dict) -> None:
        is_active = self.active is not None and chat.sid == self.active.id
        t = ev.get("type")
        if t == "_delta":
            if not is_active:
                return
            if self._delta_timer is None:      # throttle repaint to ~12 fps
                self._delta_timer = self.set_timer(0.08, self._update_stream)
            return
        if t == "stream_event":
            if is_active and not chat.stream_text:
                try:
                    self.query_one("#live", Vertical).query(".working").last().update(
                        Text("✻ " + ("Thinking…" if chat.thinking else "Working…"), style=ORANGE))
                except Exception:
                    pass
            return
        if t in ("assistant", "control_request", "_sent", "_perm_answered", "result", "_exited"):
            if is_active:
                if t in ("result", "_exited"):
                    self.refresh_local(force_tx=True)   # reload the finished turn from disk
                else:
                    self.render_live()
            if t == "control_request" and chat.perms and not is_active:
                title = next((s.title for s in self.sessions if s.id == chat.sid), "a chat")
                self.notify(f"Claude needs permission in “{title}”", severity="warning", timeout=8)
                self.alert("Claude needs you", f"Permission request in “{title}”")
            if t == "result":
                self._touch(chat.sid)
                chat.known_size = self._tx_size(chat.cli_session_id)
                if not is_active:
                    self.unseen.add(chat.sid)
                    self._save_unseen()
                    title = next((s.title for s in self.sessions if s.id == chat.sid), "a chat")
                    self.notify(f"“{title}” finished", timeout=5)
                    self.alert("Claude finished", f"“{title}” is ready")
                if getattr(chat, "restart_needed", False):
                    self._drop_chat(chat)
                self.refresh_usage()
                if is_active and self.use_probe:
                    self.refresh_probe()
            if t == "_exited" and self.chats.get(chat.sid) is chat:
                self.chats.pop(chat.sid, None)
                if self.probe is chat:
                    self.probe = None
                    self._probe_for = None
            self.update_title()
            self.update_status()

    @staticmethod
    def _tx_size(cli_id: str | None) -> int | None:
        p = sources.find_transcript(cli_id)
        try:
            return p.stat().st_size if p else None
        except OSError:
            return None

    def _drop_chat(self, chat: ChatSession) -> None:
        chat.stop()
        if self.chats.get(chat.sid) is chat:
            self.chats.pop(chat.sid, None)
        if self.probe is chat:
            self.probe, self._probe_for = None, None

    def answer_permission(self, chat: ChatSession, perm: dict, response: dict) -> None:
        async def go():
            try:
                await chat.answer(perm, response)
            except Exception as e:
                self.notify(f"Could not answer: {e}", severity="error")
            self.action_focus_prompt()
        self.run_worker(go(), group="perm")

    def _touch(self, sid: str, **fields) -> None:
        store = sources.load_store()
        fields.setdefault("last_activity", int(time.time() * 1000))
        if sid in store["chats"]:
            store["chats"][sid].update(fields)
        else:
            store["overrides"].setdefault(sid, {}).update(fields)
        sources.save_store(store)

    @work(group="send")
    async def send_prompt(self, text: str, shown: str | None = None) -> None:
        s = self.active
        if not s:
            self.notify("Start a new chat first (Ctrl+N).", severity="warning")
            return
        chat = self.chats.get(s.id)
        if chat and chat.alive and not chat.running:
            size = self._tx_size(s.cli_session_id)
            if getattr(chat, "known_size", None) is not None and size != chat.known_size:
                self._drop_chat(chat)      # desktop app / Remote Control wrote to it: reload history
        chat = await self.ensure_chat(s)
        if not chat:
            return
        atts, self.attachments = self.attachments, []
        self.render_attachments()
        if s.local and s.title in ("New chat", "Untitled"):
            s.title = text.strip().splitlines()[0][:60] or "New chat"
            self._touch(s.id, title=s.title)
            self.update_title()
            self.repaint()
        if self.tx_path is None:
            self.tx_path = sources.find_transcript(s.cli_session_id)
        try:
            chat.base_size = self.tx_path.stat().st_size if self.tx_path else 0
        except OSError:
            chat.base_size = 0
        try:
            await chat.send(text, atts, shown=shown)
        except Exception as e:
            self.notify(f"Send failed: {e}", severity="error")
            chat.live.pop() if chat.live else None
            chat.running = False
            self.render_live()

    async def ensure_chat(self, s: sources.Session) -> ChatSession | None:
        c = self.chats.get(s.id)
        if c and c.alive:
            return c
        if s.id in self.starting:
            while s.id in self.starting:
                await asyncio.sleep(0.2)
            return self.chats.get(s.id)
        self.starting.add(s.id)
        try:
            if not s.cli_session_id:
                s.cli_session_id = str(uuid.uuid4())
            resume = sources.find_transcript(s.cli_session_id) is not None
            if not os.path.isdir(s.cwd):
                self.notify(f"Folder no longer exists: {s.cwd}", severity="error")
                return None
            if local_model.is_local(s.model) and not await asyncio.to_thread(local_model.ready, s.model):
                self.update_status("Starting the local model… first load can take a minute or two")
                err = await asyncio.to_thread(local_model.start, s.model)
                if err:
                    self.notify(f"Local model: {err}", severity="error", timeout=12)
                    self.update_status()
                    return None
            c = ChatSession(s.id, s.cli_session_id, s.cwd, resume=resume, model=s.model,
                            effort=s.effort, permission_mode=s.permission_mode, on_update=self._chat_update)
            self.chats[s.id] = c
            if isinstance(self.probe, Probe) and self._probe_for == s.id:
                self.probe.stop()           # one process per session: the chat takes over
                self.probe = None
            self.update_status("Starting Claude…")
            await c.start()
            if c.error:
                self.chats.pop(s.id, None)
                self.notify(f"Could not start Claude: {c.error}", severity="error", timeout=10)
                self.update_status()
                return None
            self._capture_models(c.init_info)
            c.known_size = self._tx_size(s.cli_session_id)
            if self.active and self.active.id == s.id:
                self.probe, self._probe_for = c, s.id
            self.update_status()
            return c
        finally:
            self.starting.discard(s.id)

    # -------------------------------------------------------------- builders
    def build_nav(self, w: int) -> list[Line]:
        rows = [("+", "New chat", "Ctrl+N"), ("⌕", "Search", "Ctrl+K"), ("◇", "Model", "Ctrl+O"),
                ("◔", "Effort", "Ctrl+E"), ("⛉", "Permissions", "Ctrl+P"), ("⚙", "Settings", "F2")]
        out: list[Line] = []
        for icon, label, key in rows:
            out.append((lr(Text.assemble((f" {icon}  ", DIM), (label, FG)), Text(key + " ", style=FAINT), w), f"nav:{label}"))
            out.append((Text(""), None))
        return out[:-1]

    def _ordered(self) -> list[sources.Session]:
        groups: dict[str, list[sources.Session]] = {}
        for s in self.sessions:
            groups.setdefault(s.group, []).append(s)
        out = []
        for g in sorted(groups, key=str.lower):
            out += sorted(groups[g], key=lambda s: -s.last_activity)
        return out

    def build_sessions(self, w: int) -> list[Line]:
        if not self.sessions:
            return [(Text(" " + (self.sessions_err or "No sessions"), style=DIM), None)]
        out: list[Line] = []
        last_group = None
        for s in self.order:
            if s.group != last_group:
                if last_group is not None:
                    out.append((Text(""), None))
                g = Text(" " + s.group, style=DIM)
                g.truncate(w - 3, overflow="ellipsis")
                out.append((g + Text(" ⌄", style=FAINT), None))
                out.append((Text(""), None))
                last_group = s.group
            elif out:
                out.append((Text(""), None))
            active = self.active is not None and s.id == self.active.id
            style = f"{FG} on {BG_ACTIVE}" if active else FG
            c = self.chats.get(s.id)
            bg = f" on {BG_ACTIVE}" if active else ""
            words = bool(self.cfg.get("label_sessions"))
            if c and c.perms:
                right = Text(("needs you " if words else "") + "! ", style=ORANGE + bg)
            elif c and c.running:
                right = Text(("working " if words else "") + "● ", style=ORANGE + bg)
            elif s.id in self.unseen and words:
                right = Text("ready ✓ ", style=GREEN + bg)
            else:
                right = Text("⋯ ", style=DIM + bg) if active else Text("")
            line = lr(Text(" " + s.title, style=style), right, w, fill_style=f"on {BG_ACTIVE}" if active else "")
            out.append((line, f"select:{s.id}"))
        return out

    def build_account(self, w: int) -> list[Line]:
        name = self.ident.display_name or "unavailable"
        plan = (self.ident.plan or "").capitalize() or "plan unavailable"
        left = Text.assemble((f" {name[:1].upper() or '?'} ", f"bold #ffffff on #7b61d9"), ("  ", ""),
                             (name, FG), (" · ", DIM), (plan, DIM))
        return [(Text("─" * w, style=RULE), None), (lr(left, Text("⚙ ⌄ ", style=DIM), w), "account")]

    def update_status(self, state: str | None = None) -> None:
        try:
            cm = self.query_one("#chip-model", Chip)
        except Exception:
            return
        s = self.active
        if not s:
            for cid in ("#chip-model", "#chip-effort", "#chip-perm", "#chip-state"):
                self.query_one(cid, Chip).update("")
            return
        cm.update(Text.assemble((self.model_label(s.model), FG), (" ⌄", DIM)))
        self.query_one("#chip-effort", Chip).update(Text.assemble(((s.effort or "default effort").capitalize(), DIM), (" ⌄", FAINT)))
        self.query_one("#chip-perm", Chip).update(Text.assemble(
            (PERMISSION.get(s.permission_mode or "", s.permission_mode or "Ask permissions"), FG), (" ⌄", DIM)))
        c = self.chat_for(s)
        st = self.query_one("#chip-state", Chip)
        prompt = self.query_one("#prompt", Composer)
        if state:
            st.update(Text(state, style=ORANGE))
        elif c and c.perms:
            st.update(Text("! waiting for your approval", style=ORANGE))
        elif c and c.running:
            st.update(Text("■ Stop (Esc)", style=f"{ORANGE}"))
        elif s.id in self.starting:
            st.update(Text("Starting Claude…", style=ORANGE))
        elif c and c.alive:
            cost = f"  last turn ${c.turn_cost:.3f}" if c.turn_cost else ""
            st.update(Text("● connected" + cost, style=GREEN))
        else:
            st.update(Text("○ idle", style=FAINT))
        ph = ("Claude is working… type to queue a message, Esc to stop" if c and c.running
              else "Reply to Claude…   (/ for commands · Shift+Enter new line)")
        if prompt.placeholder != ph:
            prompt.placeholder = ph

    def build_env(self, w: int) -> list[Line]:
        s = self.active
        out: list[Line] = [(Text("Environment", style=FG2), None), (Text(""), None)]
        out.append((lr(Text.assemble(("⎚  ", DIM), ("This computer", FG)), Text("", style=FG), w), None))
        if s:
            folder = Text.assemble(("▭  ", DIM), (os.path.basename(s.cwd.rstrip("\\/")), FG))
            if s.parent_folder:
                folder.append(" · ", style=DIM)
                folder.append(s.parent_folder, style=DIM)
            folder.truncate(w, overflow="ellipsis")
            out.append((folder, None))
            b, why = self.branch
            out.append((Text.assemble(("⑂  ", DIM), (b, FG) if b else (f"git unavailable · {why}", DIM)), None))
        on, why = self.remote
        if s and s.steered_remote:
            on = True
        toggle = (Text.assemble(("●", f"{FG} on {BORDER}"), ("  ", f"on {BORDER}")) if on is False else
                  Text.assemble(("  ", f"on {GREEN}"), ("●", f"#ffffff on {GREEN}")) if on else Text("unavailable", style=FAINT))
        rc = self.rc_procs.get(s.id) if s else None
        if rc is not None and rc.poll() is None:
            toggle = Text.assemble(("  ", f"on {GREEN}"), ("●", f"#ffffff on {GREEN}"))
        out.append((lr(Text.assemble(("⎚  ", DIM), ("Remote Control", FG)), toggle, w), "remote" if s else None))
        if s:
            out.append((lr(Text.assemble(("›_ ", DIM), ("Open in terminal", FG)), Text("Ctrl+T", style=FAINT), w), "terminal"))
            out.append((lr(Text.assemble(("▭  ", DIM), ("Open folder", FG)), Text("", style=FAINT), w), f"open:{s.cwd}"))
        return out

    # right-panel sections added for the desktop parity ----------------------
    def _session_files(self) -> list[str]:
        files: list[str] = []
        items = (self.tx.items if self.tx else []) + (self.active_chat().live if self.active_chat() else [])
        for it in items:
            for t in it.tools:
                if t.get("name") in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                    f = (t.get("input") or {}).get("file_path") or (t.get("input") or {}).get("notebook_path")
                    if f and f not in files:
                        files.append(f)
        return files

    def build_changes(self, w: int) -> list[Line]:
        d = self.changes
        out: list[Line] = []
        if d:
            st = d.get("stats") or {}
            head = Text.assemble(("Changes ", FG2), (f"+{st.get('linesAdded', 0)} ", extras.ADD),
                                 (f"−{st.get('linesRemoved', 0)}", extras.DEL))
            out.append((lr(head, Text(f"{st.get('filesCount', 0)} files  Ctrl+D", style=FAINT), w), "diff:"))
            out.append((Text(""), None))
            for f in (d.get("perFileStats") or [])[:12]:
                name = Text(f.get("path", "?"), style=FG)
                right = Text.assemble((f"+{f.get('added', 0)} ", extras.ADD), (f"−{f.get('removed', 0)}", extras.DEL))
                out.append((lr(name, right, w), f"diff:{f.get('path')}"))
            return out
        files = self._session_files()
        out.append((lr(Text("Changes", style=FG2), Text(self.changes_err or "", style=FAINT), w), None))
        if files:
            out.append((Text(""), None))
            out.append((Text("Edited in this chat (click to open)", style=DIM), None))
            for f in files[-10:]:
                t = Text(os.path.basename(f), style=FG)
                out.append((lr(t, Text(os.path.basename(os.path.dirname(f)), style=FAINT), w), f"open:{f}"))
        return out

    def build_preview(self, w: int) -> list[Line]:
        texts = [it.text for it in (self.tx.items if self.tx else []) if it.kind == "assistant"][-30:]
        c = self.active_chat()
        if c:
            texts += [it.text for it in c.live] + [c.stream_text]
        for it in (self.tx.items if self.tx else [])[-60:]:
            texts += [str((t.get("input") or {}).get("command", "")) for t in it.tools]
        urls = []
        for t in texts:
            urls += extras.find_urls(t)
        urls = list(dict.fromkeys(urls))[-6:]
        pages = [f for f in self._session_files() if f.lower().endswith((".html", ".htm", ".svg", ".md", ".png", ".jpg", ".pdf"))][-6:]
        out: list[Line] = [(Text("Preview", style=FG2), None)]
        if not urls and not pages:
            return out + [(Text("Local servers and pages Claude makes show here", style=FAINT), None)]
        out.append((Text(""), None))
        for u in urls:
            out.append((lr(Text.assemble(("◍  ", DIM), (u, f"{FG} underline")), Text("open", style=FAINT), w), f"open:{u}"))
        for f in pages:
            out.append((lr(Text.assemble(("▤  ", DIM), (os.path.basename(f), f"{FG} underline")), Text("open", style=FAINT), w), f"open:{f}"))
        return out

    def build_skills(self, w: int) -> list[Line]:
        sk = self.skills
        out: list[Line] = []
        if sk is None:
            disk = catalog.scan(self.active.cwd if self.active else None)
            n = sum(1 for x in disk if x["kind"] == "skill")
            out.append((lr(Text("Skills", style=FG2), Text(f"{n} skills · {len(disk) - n} commands  ›", style=DIM), w), "skills"))
            out.append((Text(""), None))
            out.append((Text("Type / in the message box to use them", style=FAINT), None))
            return out
        on = [x for x in sk if x.get("state") == "on"]
        out.append((lr(Text("Skills", style=FG2), Text(f"{len(on)} on · {len(sk)} total  ›", style=DIM), w), "skills"))
        if self.desktop_mcp:
            out.append((Text(""), None))
            out.append((Text("Desktop-only connectors loaded: " + ", ".join(self.desktop_mcp), style=FAINT), None))
        return out

    def build_context(self, w: int) -> list[Line]:
        out: list[Line] = []
        head = Text("Context", style=FG2)
        stamp = Text(("live · " + ago(self.ctx_at)) if self.ctx else "", style=FAINT)
        out.append((lr(head, stamp, w), None))
        out.append((Text(""), None))
        ctx = self.ctx
        if not ctx:
            reason = self.ctx_err or "unavailable"
            out.append((Text("unavailable", style=DIM), None))
            out.append((Text(reason, style=FAINT), None))
            u = self.tx.last_usage if self.tx else None
            if u:
                tot = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens",
                                                       "cache_read_input_tokens", "output_tokens"))
                out.append((Text(f"Last request in transcript: {tokens(tot)} tokens", style=DIM), None))
            return out
        maxt = ctx.get("maxTokens") or ctx.get("rawMaxTokens") or 0
        total = ctx.get("totalTokens") or 0
        pct = ctx.get("percentage")
        if pct is None and maxt:
            pct = round(total / maxt * 100)
        out.append((lr(Text(f"{pct}% used", style=FG), Text(f"{tokens(total)} / {tokens(maxt)}", style=DIM), w), None))

        used: dict[str, float] = {}
        buffer: list[tuple[str, float]] = []
        deferred: list[tuple[str, float]] = []
        for c in ctx.get("categories") or []:
            name, n, kind = c.get("name", "?"), float(c.get("tokens") or 0), c.get("kind")
            if c.get("isDeferred") or kind == "deferred" or "(deferred)" in name:
                deferred.append((name, n))
            elif kind in ("buffer", "free"):
                buffer.append((name, n))
            else:
                if name.startswith("MCP"):
                    name = "System tools"
                used[name] = used.get(name, 0) + n
        used_rows = sorted(used.items(), key=lambda kv: -kv[1])
        parts = [(n, CAT_COLORS.get(k, CAT_COLORS["Custom agents"])) for k, n in used_rows]
        parts += [(n, CAT_COLORS.get(k, CAT_COLORS["Free space"])) for k, n in buffer]
        out.append((bar(parts, maxt or total, w), None))
        out.append((Text(""), None))

        def row(name: str, n: float, pct_text: str | None = None, link: bool = False, action=None, deferred=False):
            color = CAT_COLORS.get(name, CAT_COLORS["Custom agents"])
            left = Text.assemble(("■ ", CAT_COLORS["Autocompact buffer"] if deferred else color),
                                 (name, f"{FG2} underline" if link else FG2))
            p = pct_text if pct_text is not None else (f"{n / maxt * 100:.1f}%" if maxt else "—")
            right = Text.assemble((f"{tokens(n):>6}", DIM), (f"{p:>7}" if p != "—" else "    —", DIM))
            return (lr(left, right, w), action)

        for k, n in used_rows:
            link = k in ("Skills", "Custom agents", "Memory files")
            act = {"Custom agents": "toggle:agents", "Memory files": "toggle:memory"}.get(k)
            out.append(row(k, n, link=link, action=act))
        out.append((Text(""), None))
        for k, n in buffer:
            out.append(row(k, n))
        out.append((Text(""), None))
        for k, n in deferred:
            out.append(row(k, n, pct_text="—", deferred=True))
        out.append((Text(""), None))

        mem = ctx.get("memoryFiles") or []
        agents = ctx.get("agents") or []
        for key, label, items, fmt in (
            ("memory", "Memory files", mem, lambda m: (os.path.basename(m.get("path", "?")) + f" ({m.get('type', '')})", m.get("tokens"))),
            ("agents", "Custom agents", agents, lambda a: (a.get("agentType", "?"), a.get("tokens"))),
        ):
            arrow = "⌄" if self.show[key] else "›"
            out.append((lr(Text.assemble((f"{arrow}  ", DIM), (label, FG2)), Text(str(len(items)), style=DIM), w),
                        f"toggle:{key}"))
            if self.show[key]:
                for it in items:
                    name, tk = fmt(it)
                    out.append((lr(Text("     " + name, style=DIM), Text(tokens(tk), style=FAINT), w), f"toggle:{key}"))
        return out

    def build_usage(self, w: int) -> list[Line]:
        u = self.usage
        plan = (self.ident.plan or "").capitalize()
        out: list[Line] = [(lr(Text("Plan usage", style=FG2), Text(plan, style=DIM), w), None), (Text(""), None)]
        if u is None:
            return out + [(Text("loading…", style=DIM), None)]
        if not u.limits:
            return out + [(Text("unavailable", style=DIM), None), (Text(u.error or "", style=FAINT), None)]
        for lim in u.limits:
            p = lim.percent or 0
            color = RED if p >= 90 else ORANGE if p >= 75 else CAT_COLORS["Messages"]
            label = Text(lim.label, style=FG)
            if lim.active:
                label.append("  ●", style=ORANGE)
            out.append((lr(label, Text(f"{p:.0f}% used", style=DIM), w), None))
            out.append((bar([(p, color), (100 - p, CAT_COLORS["Free space"])], 100, w), None))
            out.append((Text(reset_text(lim.resets_at), style=DIM), None))
            out.append((Text(""), None))
        if u.breakdown:
            out.append((Text("Last 7 days by surface", style=DIM), None))
            for name, share, of_limit in u.breakdown:
                if share <= 0:
                    continue
                out.append((lr(Text.assemble(("■ ", CAT_COLORS["Messages"]), (name, FG2)),
                               Text(f"{share:>3.0f}% · {of_limit:.0f}% of limit", style=DIM), w), None))
            out.append((Text(""), None))
        extra = "on" if u.extra_enabled else "off"
        out.append((lr(Text("Extra usage", style=DIM), Text(u.extra_used or extra, style=DIM), w), None))
        stamp = f"Updated {clock(__import__('datetime').datetime.fromtimestamp(u.fetched_at))}" if u.fetched_at else ""
        out.append((Text(stamp + ("  ·  " + u.error if u.error else ""), style=FAINT), None))
        return out

    @staticmethod
    def _conn_name(raw: str) -> str:
        n = raw
        if n.startswith("plugin:"):
            n = n.split(":")[-1]
        if n.startswith("claude.ai "):
            n = n[len("claude.ai "):]
        return n[:1].upper() + n[1:]

    def build_connectors(self, w: int) -> list[Line]:
        out: list[Line] = [(Text("Connectors", style=FG2), None), (Text(""), None)]
        if self.mcp is None:
            return out + [(Text("unavailable", style=DIM), None), (Text(self.mcp_err or "", style=FAINT), None)]
        rank = {"failed": 0, "needs-auth": 0, "pending": 1, "connected": 2, "disabled": 3}
        servers = sorted(self.mcp, key=lambda s: (rank.get(s.get("status"), 1), self._conn_name(s.get("name", "")).lower()))
        problems = [s for s in servers if s.get("status") != "connected"]
        shown = servers if self.show["more"] else (problems[:3] or servers[:3])
        for s in shown:
            raw = s.get("name", "?")
            name = self._conn_name(raw)
            st = s.get("status")
            if st == "failed":
                right, act = Text("Reconnect", style=ORANGE), f"reconnect:{raw}"
            elif st == "needs-auth":
                right, act = Text("Connect", style=ORANGE), f"connect:{raw}"
            elif st == "pending":
                right, act = Text("Connecting…", style=DIM), None
            elif st == "disabled":
                right, act = Text("Off · turn on", style=FAINT), f"mcpon:{raw}"
            else:
                right, act = Text(f"{len(s.get('tools') or [])} tools  ⋯", style=FAINT), f"mcpmenu:{raw}"
            left = Text.assemble((f" {name[:1].upper()} ", f"{DIM} on {BG_CHIP}"), ("  ", ""), (name, FG))
            out.append((lr(left, right, w), act))
        hidden = len(servers) - len(shown)
        if hidden > 0 or self.show["more"]:
            out.append((Text("Show less" if self.show["more"] else f"Show more", style=DIM), "toggle:more"))
        if self.mcp_err:
            out.append((Text(self.mcp_err, style=FAINT), None))
        return out

    # --------------------------------------------------------------- actions
    def select_session(self, s: sources.Session) -> None:
        if self.active and s.id == self.active.id:
            return
        self._selected_id = s.id
        if s.id in self.unseen:
            self.unseen.discard(s.id)
            self._save_unseen()
        self.active = s
        if not sources.DEMO:
            self.ctx, self.mcp = None, None
            self.ctx_err = "starting claude CLI probe…"
            self.mcp_err = "waiting for claude CLI…"
        self.tx, self.tx_path, self.tx_err = None, None, None
        self.render_transcript()
        self.update_title()
        self.repaint()
        self.refresh_local(force_tx=True)
        self._touch_focus(s)

    def _save_unseen(self) -> None:
        store = sources.load_store()
        store["unseen"] = sorted(self.unseen)
        sources.save_store(store)

    def _touch_focus(self, s: sources.Session) -> None:
        if s.local:
            self._touch(s.id, last_focused=int(time.time() * 1000), last_activity=s.last_activity)

    def handle_action(self, action: str) -> None:
        kind, _, arg = action.partition(":")
        if kind == "select":
            s = next((x for x in self.sessions if x.id == arg), None)
            if s:
                self.select_session(s)
        elif kind == "toggle":
            self.show[arg] = not self.show[arg]
            self.repaint()
        elif kind == "reconnect":
            self.reconnect(arg)
        elif kind == "connect":
            self.mcp_auth(arg)
        elif kind == "mcpon":
            self.mcp_toggle(arg, True)
        elif kind == "mcpmenu":
            self.push_screen(PickerScreen(self._conn_name(arg), [("reconnect", "Reconnect", ""),
                                                                  ("off", "Turn off", "Disable for this session"),
                                                                  ("auth", "Sign in again", "")]),
                             lambda v: v and (self.reconnect(arg) if v == "reconnect" else
                                              self.mcp_toggle(arg, False) if v == "off" else self.mcp_auth(arg)))
        elif kind == "open":
            try:
                extras.open_target(arg)
            except Exception as e:
                self.notify(f"Could not open {arg}: {e}", severity="error")
        elif kind == "diff":
            self.action_diff(arg or None)
        elif kind == "skills":
            self.action_skills()
        elif kind == "remote":
            self.action_remote()
        elif kind == "terminal":
            self.action_terminal()
        elif kind == "attach":
            self.action_attach()
        elif kind == "unattach":
            self.attachments = [a for a in self.attachments if a["path"] != arg]
            self.render_attachments()
        elif kind == "pick":
            self.action_pick(arg)
        elif kind == "stop":
            self.action_stop()
        elif kind == "nav":
            if arg == "New chat":
                self.action_new_chat()
            elif arg == "Search":
                self.action_search()
            elif arg == "Model":
                self.action_pick("model")
            elif arg == "Effort":
                self.action_pick("effort")
            elif arg == "Permissions":
                self.action_pick("perm")
            elif arg == "Settings":
                self.action_settings()
        elif kind == "account":
            self.action_account()
        elif kind == "settings":
            self.action_settings(arg or "setup")
        elif kind == "usage":
            self._reveal_panel()
            self.refresh_usage()
            self.call_after_refresh(lambda: self.query_one("#usage").scroll_visible())
        elif kind == "mcp":
            self._reveal_panel()
            self.show["more"] = True
            self.repaint()
            self.call_after_refresh(lambda: self.query_one("#connectors").scroll_visible())

    def _reveal_panel(self) -> None:
        r = self.query_one("#right")
        if not r.display:
            if self.size.width < 130:
                self.notify("Widen the window to see the right panel (it hides under 130 columns).", timeout=4)
            else:
                config.set_app("show_right_panel", True)
                self.apply_app_config()

    def action_handle_action(self, action: str) -> None:
        self.handle_action(action)

    # pickers ---------------------------------------------------------------
    def action_pick(self, what: str) -> None:
        s = self.active
        if not s:
            self.notify("Open or start a chat first.", severity="warning")
            return
        if what == "model":
            models = [m for m in (self.models or FALLBACK_MODELS)]
            opts = [(m["value"], m.get("displayName") or m["value"], m.get("description") or "") for m in models]
            cur = s.model or "default"
            if cur not in [o[0] for o in opts]:
                opts.insert(0, (cur, self.model_label(cur), "current"))
            # every provider and local model, from the last scan (kept on disk), always in the same list
            opts += [(m.value, m.label, self._model_desc(m)) for m in local_model._cache[1]
                     if m.value not in [o[0] for o in opts]]
            self.refresh_models()
            self.push_screen(PickerScreen("Model", opts, cur), lambda v: v and self.apply_setting("model", v))
        elif what == "effort":
            self.push_screen(PickerScreen("Effort", EFFORTS, s.effort), lambda v: v and self.apply_setting("effort", v))
        elif what == "perm":
            self.push_screen(PickerScreen("Permission mode", PERM_MODES, s.permission_mode or "default"),
                             lambda v: v and self.apply_setting("permission_mode", v))

    @staticmethod
    def _model_desc(m) -> str:
        if m.remote:
            return f"Provider · {m.ctx // 1024}k context" + (f" · {m.note}" if m.note else "")
        return (("● running" if m.running else "○ starts on use") + f" · on this PC · {m.ctx // 1024}k context"
                + (f" · {m.note}" if m.note else ""))

    @work(group="models", exclusive=True)
    async def refresh_models(self) -> None:
        """Rescan providers and local servers in the background; the next picker shows the result."""
        if time.time() - local_model._cache[0] > 60:
            await asyncio.to_thread(local_model.models, True)

    @work(group="local", exclusive=True)
    async def pick_local(self, name: str = "") -> None:
        """/local: list the local models on this PC and switch the chat to one."""
        self.update_status("Looking for local models…")
        ms = await asyncio.to_thread(local_model.models, True)
        self.update_status()
        if not ms:
            self.notify("No local models found. Install colibri, LM Studio (with a chat model) or Ollama, "
                        "or add an endpoint in Settings › Local models.", severity="warning", timeout=10)
            return
        if name:
            hit = next((m for m in ms if name.lower() in m.value.lower()), None)
            if not hit:
                self.notify(f"No local model matches '{name}'.", severity="warning")
                return
            return self.apply_setting("model", hit.value)
        cur = self.active.model if self.active else None
        opts = [(m.value, m.label, self._model_desc(m)) for m in ms]
        self.push_screen(PickerScreen("Local and provider models", opts, cur),
                         lambda v: v and self.apply_setting("model", v))

    @work(group="setting")
    async def apply_setting(self, key: str, value: str) -> None:
        s = self.active
        if not s:
            return
        if key == "model" and value != s.model and (local_model.is_local(value) or local_model.is_local(s.model)):
            # to/from/between local models: a trimmed copy for the new model's context, new process + URL
            if not await self.handoff(s, value):
                return
        setattr(s, key, value)
        store = sources.load_store()
        if s.id in store["chats"]:
            store["chats"][s.id][key] = value
        else:
            store["overrides"].setdefault(s.id, {})[key] = value
        store["defaults"][key] = value          # new chats start with your latest choice
        sources.save_store(store)
        self.repaint()
        c = self.chat_for(s)
        label = {"model": self.model_label(value), "effort": value.capitalize(),
                 "permission_mode": PERMISSION.get(value, value)}[key]
        if not (c and c.alive):
            self.notify(f"{key.replace('_', ' ').capitalize()}: {label} (applies to your next message)", timeout=3)
            return
        try:
            if key == "model":
                await c.request("set_model", timeout=30, model=None if value == "default" else value)
            elif key == "permission_mode":
                try:
                    await c.request("set_permission_mode", timeout=30, mode=value)
                except Exception:
                    await c.request("set_permission_mode", timeout=30, mode=PERM_FLAG.get(value, value))
            elif key == "effort":
                c.effort = value
                if c.running:
                    c.restart_needed = True   # effort is a launch flag: restart after this turn
                else:
                    self._drop_chat(c)
            self.notify(f"{key.replace('_', ' ').capitalize()}: {label}", timeout=3)
        except Exception as e:
            self.notify(f"Could not change {key}: {e}", severity="error")
        self.update_status()

    async def handoff(self, s: sources.Session, value: str) -> bool:
        """Move the chat between Claude and the local model as a cleaned copy (the original stays)."""
        to_local = local_model.is_local(value)
        if to_local and not local_model.get(value):
            self.notify(f"Local model not found: {value}", severity="error")
            return False
        c = self.chat_for(s)
        if c and c.running:
            self.notify("Wait for the current reply to finish (or Esc to stop), then switch.", severity="warning")
            return False
        if c:
            self._drop_chat(c)
        if s.cli_session_id and sources.find_transcript(s.cli_session_id):
            try:
                new_id, st = await asyncio.to_thread(local_model.handoff, s.cli_session_id,
                                                     "local" if to_local else "claude", local_model.budget(value))
            except Exception as e:
                self.notify(f"Handoff failed: {e}", severity="error", timeout=10)
                return False
            old = s.cli_session_id
            s.cli_session_id = new_id
            self._touch(s.id, cli_session_id=new_id)
            self.tx_path = None
            cut = f", {st['dropped']} older messages left out" if st["dropped"] else ""
            self.notify(f"Chat handed to {'the local model' if to_local else 'Claude'}: {st['kept']} messages{cut}. "
                        f"Original kept as {old[:8]}.", timeout=8)
        if to_local:
            self.update_status(f"Starting {local_model.label(value)}…")
            err = await asyncio.to_thread(local_model.start, value)
            self.update_status()
            if err:
                self.notify(f"Local model: {err}", severity="error", timeout=12)
        return True

    def action_search(self) -> None:
        opts = [(s.id, s.title, f"{s.group} · {model_name(s.model) if s.model else 'default'}")
                for s in sorted(self.sessions, key=lambda s: -s.last_activity)]
        if not opts:
            return
        self.push_screen(PickerScreen("Open a chat", opts, self.active.id if self.active else None),
                         lambda v: v and self.handle_action(f"select:{v}"))

    def action_new_chat(self) -> None:
        recent: list[str] = []
        for s in sorted(self.sessions, key=lambda s: -s.last_activity):
            if s.cwd and s.cwd not in recent and os.path.isdir(s.cwd):
                recent.append(s.cwd)
        default = self.active.cwd if self.active and os.path.isdir(self.active.cwd) else str(sources.HOME)
        self.push_screen(NewChatScreen(default, recent[:8]), self._create_chat)

    def _create_chat(self, folder: str | None) -> None:
        if not folder:
            return
        store = sources.load_store()
        d = store["defaults"]
        now = int(time.time() * 1000)
        cid = "cdcli_" + uuid.uuid4().hex
        rec = {"title": "New chat", "cwd": folder, "cli_session_id": str(uuid.uuid4()),
               "model": d.get("model") or (self.active.model if self.active else None),
               "effort": d.get("effort") or (self.active.effort if self.active else None),
               "permission_mode": d.get("permission_mode") or "default",
               "created": now, "last_activity": now, "last_focused": now}
        store["chats"][cid] = rec
        sources.save_store(store)
        s = sources.local_sessions({"chats": {cid: rec}, "overrides": {}})[0]
        self.sessions.append(s)
        self.order = self._ordered()
        self.select_session(s)
        self.action_focus_prompt()

    # chat control ------------------------------------------------------------
    def action_stop(self) -> None:
        c = self.active_chat()
        if not (c and c.running):
            return

        async def go():
            try:
                await c.interrupt()
                self.notify("Stopped", timeout=2)
            except Exception as e:
                self.notify(f"Stop failed: {e}", severity="warning")
        self.run_worker(go(), group="stop")

    async def run_action(self, action, default_namespace=None) -> bool:
        """On Settings, editors and dialogs only Ctrl+Q and Esc belong to the app; other keys go to the screen."""
        if (isinstance(action, str) and len(self.screen_stack) > 1
                and (default_namespace is None or default_namespace is self)):
            name = action.split("(")[0].split(".")[-1]
            if name not in ("quit", "escape"):
                return False
        return await super().run_action(action, default_namespace)

    async def action_quit_key(self) -> None:
        await self.action_quit()

    def action_escape(self) -> None:
        if isinstance(self.screen, (SettingsScreen, FileEditor)):
            self.screen.action_close()        # the screen handles unsaved changes itself
            return
        if isinstance(self.screen, MODALS):
            self.screen.dismiss(None)
            return
        if self.slash_visible():
            self.query_one("#slashpop", OptionList).display = False
            return
        if self.running():
            self.action_stop()
        elif isinstance(self.focused, (Input, Composer)):
            self.set_focus(None)
        else:
            self.action_focus_prompt()

    def _pending_perm(self):
        c = self.active_chat()
        return (c, c.perms[0]) if c and c.perms else (None, None)

    def action_perm(self, choice: str) -> None:
        c, p = self._pending_perm()
        if not p:
            if choice == "deny":
                return
            return
        cards = [w for w in self.query(PermissionCard) if w.perm is p]
        if cards and p.get("tool_name") != "AskUserQuestion":
            cards[0].decide(choice)

    def action_key_a(self) -> None:
        c, p = self._pending_perm()
        if p:
            self.action_perm("always" if p.get("permission_suggestions") else "allow")
        else:
            self.handle_action("toggle:agents")

    # ---- connectors -------------------------------------------------------
    @work(group="mcpauth")
    async def mcp_auth(self, server: str) -> None:
        p = self.probe
        if not p or not p.alive:
            self.notify("Claude is still starting; try again in a moment.", severity="warning")
            return
        try:
            r = await p.request("mcp_authenticate", timeout=60, serverName=server)
        except Exception as e:
            self.notify(f"{self._conn_name(server)}: {e}", severity="error", timeout=8)
            return
        if r.get("authUrl"):
            extras.open_target(r["authUrl"])
            self.notify(f"Finish signing in to {self._conn_name(server)} in your browser…", timeout=10)
        for _ in range(90):
            await asyncio.sleep(2)
            if self.probe is not p or not p.alive:
                return
            try:
                st = await p.request("mcp_status", timeout=30)
            except Exception:
                return
            self.mcp = st.get("mcpServers") or []
            self.repaint()
            srv = next((x for x in self.mcp if x.get("name") == server), None)
            if srv and srv.get("status") == "connected":
                self.notify(f"{self._conn_name(server)} connected", timeout=4)
                return

    @work(group="mcptoggle")
    async def mcp_toggle(self, server: str, enabled: bool) -> None:
        p = self.probe
        if not p or not p.alive:
            self.notify("Claude is not running yet", severity="warning")
            return
        try:
            await p.request("mcp_toggle", timeout=60, serverName=server, enabled=enabled)
            self.notify(f"{self._conn_name(server)} turned {'on' if enabled else 'off'}", timeout=3)
        except Exception as e:
            self.notify(f"{self._conn_name(server)}: {e}", severity="warning")
        await self._query_probe()

    # ---- attachments --------------------------------------------------------
    def render_attachments(self) -> None:
        bar = self.query_one("#attachbar", Static)
        if not self.attachments:
            bar.update("")
            bar.display = False
            return
        t = Text()
        for a in self.attachments:
            t.append(f" 📎 {a['name']} ", style=f"{FG} on {BG_CHIP}")
            t.append("  ", style=DIM)
        t.append("Ctrl+U add more · /attach clear to remove", style=FAINT)
        bar.update(t)
        bar.display = True

    def add_attachment(self, path: str | None) -> None:
        if not path:
            return
        try:
            a = extras.make_attachment(path)
        except Exception as e:
            self.notify(f"Can't attach: {e}", severity="error")
            return
        if not any(x["path"] == a["path"] for x in self.attachments):
            self.attachments.append(a)
        self.render_attachments()
        self.action_focus_prompt()

    def action_attach(self) -> None:
        start = self.active.cwd if self.active else str(sources.HOME)
        self.push_screen(AttachScreen(start), self.add_attachment)

    @work(thread=True, group="paste")
    def action_paste_image(self) -> None:
        path = extras.clipboard_image()
        if path:
            self.call_from_thread(self.add_attachment, path)
        else:
            self.call_from_thread(self.notify, "No image or file on the clipboard", severity="warning")

    # ---- outside windows ---------------------------------------------------
    def action_terminal(self, cmd: str | None = None, booted: bool = False) -> None:
        s = self.active
        cwd = s.cwd if s and os.path.isdir(s.cwd) else str(sources.HOME)
        args: list[str] = []
        if cmd:
            args = [cmd]
        elif s and s.cli_session_id and sources.find_transcript(s.cli_session_id):
            args = ["--resume", s.cli_session_id]
        loc = s.model if s and local_model.is_local(s.model) and not cmd else None
        if loc and not booted:
            async def boot():               # start() returns at once when the server is already up
                self.update_status(f"Starting {local_model.label(loc)}…")
                err = await asyncio.to_thread(local_model.start, loc)
                self.update_status()
                if err:
                    self.notify(f"Local model: {err}", severity="error", timeout=12)
                else:
                    self.action_terminal(cmd, booted=True)
            self.run_worker(boot(), group="local-boot", exclusive=True)
            return
        if extras.open_console(args, cwd, title=f"{'Local' if loc else 'Claude'} {cmd or (s.title if s else '')}",
                               local=loc) is None:
            self.notify("claude CLI not found on PATH", severity="error")
        else:
            self.notify(f"Opened {'`claude ' + cmd + '`' if cmd else 'this chat'} in a terminal window", timeout=4)

    def action_remote(self) -> None:
        s = self.active
        if not s:
            return
        rc = self.rc_procs.get(s.id)
        if rc is not None and rc.poll() is None:
            try:
                import subprocess as _sp
                if os.name == "nt":
                    _sp.run(["taskkill", "/PID", str(rc.pid), "/T", "/F"], capture_output=True, creationflags=extras.NOWIN)
                else:
                    rc.terminate()
            except Exception:
                rc.kill()
            self.rc_procs.pop(s.id, None)
            self.notify("Remote Control off for this chat", timeout=3)
        else:
            if not (s.cli_session_id and sources.find_transcript(s.cli_session_id)):
                self.notify("Send a first message, then turn on Remote Control.", severity="warning")
                return
            import shutil as _sh, subprocess as _sp
            exe = _sh.which("claude")
            if not exe:
                self.notify("claude CLI not found", severity="error")
                return
            env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
            self.rc_procs[s.id] = _sp.Popen([exe, "--resume", s.cli_session_id, "--remote-control", s.title[:40]],
                                           cwd=s.cwd, env=env, creationflags=getattr(_sp, "CREATE_NEW_CONSOLE", 0))
            self.notify("Remote Control on: this chat is now reachable from claude.ai and the mobile app. "
                        "Keep the small console window open.", timeout=8)
        self.repaint()

    def action_diff(self, path: str | None = None) -> None:
        d = self.changes
        if not d:
            self.notify(self.changes_err or "No changes found", timeout=3)
            return
        body = Text()
        for fh in d.get("hunks") or []:
            if path and fh.get("path") != path:
                continue
            body.append(f"{fh.get('path')}\n", style=f"bold {FG}")
            body.append_text(extras.hunks_text(fh))
            body.append("\n\n")
        if not body.plain.strip():
            body = Text("No line changes to show (binary or untracked file).", style=DIM)
        root = self.active.cwd if self.active else ""
        actions = [("openfile", "Open file")] if path else []

        def done(v):
            if v == "openfile" and path:
                self.handle_action(f"open:{os.path.join(root, path)}")
        self.push_screen(TextScreen(f"Changes · {path or 'all files'}", body, actions), done)

    def action_skills(self) -> None:
        sk = self.skills or [{"name": c["name"], "description": c["description"], "state": "on",
                              "source": c["source"] + " " + c["kind"]}
                             for c in catalog.scan(self.active.cwd if self.active else None)]
        body = Text()
        for x in sorted(sk, key=lambda x: (x.get("state") != "on", x.get("name", ""))):
            body.append("● " if x.get("state") == "on" else "○ ", style=extras.ADD if x.get("state") == "on" else FAINT)
            body.append(x.get("display_name") or x.get("name", "?"), style=FG)
            body.append(f"  · {x.get('source', '')}\n", style=FAINT)
            if x.get("description"):
                body.append("    " + x["description"][:160] + "\n", style=DIM)
        self.push_screen(TextScreen(f"Skills ({len(sk)}) · use them with /skill-name or just ask", body or Text("none")))

    @work(group="reconnect")
    async def reconnect(self, server: str) -> None:
        if not self.probe or not self.probe.alive:
            self.notify("claude CLI is not running", severity="warning")
            return
        self.notify(f"Reconnecting {self._conn_name(server)}…", timeout=3)
        try:
            await self.probe.request("mcp_reconnect", timeout=60, serverName=server)
            self.notify(f"{self._conn_name(server)} reconnected", timeout=4)
        except Exception as e:
            self.notify(f"{self._conn_name(server)}: {e}", severity="warning", timeout=6)
        await self._query_probe()

    def action_refresh(self) -> None:
        self.refresh_local(force_tx=not self.running())
        self.refresh_usage()
        if self.use_probe:
            if self.probe and self.probe.alive:
                self.refresh_probe()
            else:
                self.restart_probe()
        self.notify("Refreshing live data…", timeout=2)

    def action_move(self, d: int) -> None:
        if not self.order:
            return
        if isinstance(self.focused, (Input, Composer)) and self.focused.value:
            return
        idx = next((i for i, s in enumerate(self.order) if self.active and s.id == self.active.id), 0)
        self.handle_action(f"select:{self.order[(idx + d) % len(self.order)].id}")

    def action_scroll_tx(self, d: int) -> None:
        sc = self.query_one("#transcript", VerticalScroll)
        sc.scroll_to(y=sc.scroll_y + d * max(sc.size.height - 3, 5), animate=False)

    def action_tx_end(self) -> None:
        if not isinstance(self.focused, (Input, Composer)):
            self.query_one("#transcript", VerticalScroll).scroll_end(animate=False)

    def action_focus_prompt(self) -> None:
        if isinstance(self.screen, MODALS):
            return
        if self._pending_perm()[1]:
            return  # keep focus on the permission card
        self.query_one("#prompt", Composer).focus()

    def action_paste_clipboard(self) -> None:
        """Ctrl+V: image on the clipboard -> attachment, otherwise paste the full text."""
        def work_():
            img = extras.clipboard_image()
            if img:
                self.call_from_thread(self.add_attachment, img)
                return
            txt = extras.clipboard_text()
            if txt:
                def put():
                    comp = self.query_one("#prompt", Composer)
                    comp.focus()
                    comp.insert_paste(txt)
                self.call_from_thread(put)
        self.run_worker(work_, thread=True, group="paste")

    def action_help(self) -> None:
        body = Text()
        rows = [
            ("Chat", [("Enter", "send"), ("Shift+Enter / Ctrl+J", "new line"), ("Esc", "stop Claude / close"),
                      ("/", "commands and skills — works anywhere in the message, for every skill"),
                      ("Tab", "insert the highlighted command"), ("Ctrl+U", "attach a file"), ("Ctrl+V / Alt+V", "paste text or image")]),
            ("Chats", [("Ctrl+N", "new chat"), ("Ctrl+K", "find a chat"), ("Ctrl+↑ / Ctrl+↓", "previous / next chat"),
                       ("PgUp / PgDn", "scroll"), ("Ctrl+T", "open this chat in the real CLI")]),
            ("Settings", [("F2 / Ctrl+,", "Settings"), ("Ctrl+O", "model"), ("Ctrl+E", "effort"), ("Ctrl+P", "permission mode"),
                          ("Ctrl+Y", "transcript view: normal → focus → thinking → verbose"), ("Ctrl+B", "right panel")]),
            ("Panel", [("Ctrl+D", "changes (diff)"), ("Ctrl+R", "refresh live data"), ("m / s / a", "memory files / more connectors / agents")]),
            ("Permission prompts", [("y", "allow once"), ("a", "always allow"), ("n", "deny")]),
            ("App", [("F1 / ?", "this help"), ("Ctrl+Q", "quit")]),
        ]
        for head, keys in rows:
            body.append(head + "\n", style=f"bold {FG}")
            for k, d in keys:
                body.append(f"  {k:<24}", style=ORANGE)
                body.append(d + "\n", style=FG2)
            body.append("\n")
        body.append("Commands handled here\n", style=f"bold {FG}")
        body.append("  " + LOCAL_CMDS + "\n\n", style=FG2)
        body.append("Open the real interactive CLI in a new window\n", style=f"bold {FG}")
        body.append("  " + " ".join(sorted(CONSOLE_CMDS)) + "\n\n", style=FG2)
        body.append("Everything else — including your skills (/name) — is sent to Claude.", style=DIM)
        self.push_screen(TextScreen("Keyboard shortcuts & commands", body))

    @on(Composer.Submitted, "#prompt")
    def submitted(self, ev: Composer.Submitted) -> None:
        comp = ev.composer
        shown = ev.value.strip()
        full = comp.expand(ev.value).strip()
        comp.clear_all()
        self.query_one("#slashpop", OptionList).display = False
        if not full and not self.attachments:
            return
        raw, cmd = full, full
        word, _, rest = cmd.partition(" ")
        rest = rest.strip()
        if not word.startswith("/"):
            self.send_prompt(full, shown)
        elif word in ("/refresh", "/r"):
            self.action_refresh()
        elif word in ("/quit", "/exit", "/q"):
            self.exit()
        elif word in ("/new", "/clear"):
            self.action_new_chat()
        elif word == "/stop":
            self.action_stop()
        elif word == "/attach":
            if rest == "clear":
                self.attachments = []
                self.render_attachments()
            elif rest:
                self.add_attachment(rest)
            else:
                self.action_attach()
        elif word == "/paste":
            self.action_paste_image()
        elif word in ("/diff", "/changes"):
            self.action_diff(rest or None)
        elif word == "/open":
            self.handle_action(f"open:{rest or (self.active.cwd if self.active else '.')}")
        elif word == "/terminal":
            self.action_terminal()
        elif word == "/skills":
            self.action_skills()
        elif word in ("/remote-control", "/rc"):
            self.action_remote()
        elif word == "/resume":
            self.action_search()
        elif word in ("/settings", "/config"):
            self.action_settings()
        elif word == "/instructions":
            self.push_screen(FileEditor(config.USER_MEMORY, "Personal instructions"))
        elif word == "/account":
            self.action_account()
        elif word == "/view":
            if rest in VIEWS:
                config.set_app("transcript_view", rest)
                self.apply_app_config(rerender=True)
                self.notify(f"Transcript view: {rest.capitalize()}", timeout=2)
            else:
                self.action_cycle_view()
        elif word in CONSOLE_CMDS:
            self.action_terminal(cmd)
        elif word == "/local":
            self.pick_local(rest)
        elif word == "/claude" and local_model.installed():
            self.apply_setting("model", rest if rest in ("opus", "sonnet", "haiku") else "default")
        elif word == "/model":
            if rest:
                self.apply_setting("model", rest)
            else:
                self.action_pick("model")
        elif word == "/effort":
            if rest in [e[0] for e in EFFORTS]:
                self.apply_setting("effort", rest)
            else:
                self.action_pick("effort")
        elif word in ("/permissions", "/mode"):
            if rest in [p[0] for p in PERM_MODES]:
                self.apply_setting("permission_mode", rest)
            else:
                self.action_pick("perm")
        elif word == "/usage":
            self.handle_action("usage:show")
        elif word == "/context":
            self._reveal_panel()
            self.refresh_probe()
            self.query_one("#context").scroll_visible()
        elif word in ("/mcp", "/connectors"):
            self.handle_action("mcp:show")
        elif word in ("/help", "/?"):
            self.action_help()
        else:
            self.send_prompt(full, shown)

    @on(Button.Pressed)
    def _unhandled_button(self, ev: Button.Pressed) -> None:
        ev.stop()

    def on_click(self, ev: Click) -> None:
        if getattr(ev.widget, "id", None) == "send":
            comp = self.query_one("#prompt", Composer)
            if comp.text.strip() or self.attachments:
                self.submitted(Composer.Submitted(comp, comp.text))

    def on_unmount(self) -> None:
        if isinstance(self.probe, Probe):
            self.probe.stop()
        for c in list(self.chats.values()):
            c.stop()
        # Remote Control windows are left running on purpose: closing them ends RC.
