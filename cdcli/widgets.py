"""Interactive pieces: pickers, the new-chat dialog, permission cards, status chips."""
from __future__ import annotations

import json
import os

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.events import Key, Paste
from textual.message import Message
from textual.widgets import Button, Input, OptionList, Static, TextArea
from textual.widgets.option_list import Option

from .extras import tool_diff
from .fmt import DIM, FAINT, FG, FG2, ORANGE

LONG_PASTE_CHARS = 800      # bigger pastes collapse into a chip, like the CLI
LONG_PASTE_LINES = 10


class Composer(TextArea):
    """Multi-line prompt box.

    Enter sends · Shift+Enter / Ctrl+J / Alt+Enter new line · pastes keep every line;
    long pastes become "[Pasted text #n +N lines]" and are expanded when sent;
    an empty paste or a pasted image path attaches the clipboard image / file.
    """

    class Submitted(Message):
        def __init__(self, composer: "Composer", value: str):
            super().__init__()
            self.composer = composer
            self.value = value

        @property
        def control(self) -> "Composer":
            return self.composer

    def __init__(self, **kw):
        super().__init__(soft_wrap=True, compact=True, highlight_cursor_line=False,
                         show_line_numbers=False, tab_behavior="focus", **kw)
        self.pastes: dict[int, str] = {}
        self._paste_n = 0

    @property
    def value(self) -> str:
        return self.text

    @value.setter
    def value(self, v: str) -> None:
        self.load_text(v)
        self.move_cursor(self.document.end)

    def expand(self, text: str) -> str:
        """Replace paste chips with the full pasted text."""
        for n, full in self.pastes.items():
            text = text.replace(self.chip_for(n, full), full)
        return text

    @staticmethod
    def chip_for(n: int, full: str) -> str:
        lines = full.count("\n") + 1
        return f"[Pasted text #{n} +{lines} lines]" if lines > 1 else f"[Pasted text #{n} {len(full)} chars]"

    def clear_all(self) -> None:
        self.load_text("")
        self.pastes.clear()

    async def _on_key(self, event: Key) -> None:
        app = self.app
        if getattr(app, "slash_visible", lambda: False)():
            if event.key in ("up", "down"):
                event.prevent_default(); event.stop()
                app.slash_move(-1 if event.key == "up" else 1)  # type: ignore[attr-defined]
                return
            if event.key in ("tab", "enter"):
                event.prevent_default(); event.stop()
                app.slash_accept(send=event.key == "enter")  # type: ignore[attr-defined]
                return
        if event.key == "enter":
            event.prevent_default(); event.stop()
            self.post_message(self.Submitted(self, self.text))
            return
        if event.key in ("shift+enter", "ctrl+j", "alt+enter", "ctrl+enter"):
            event.prevent_default(); event.stop()
            self.insert("\n")
            return
        await super()._on_key(event)

    def insert_paste(self, text: str) -> None:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if len(text) > LONG_PASTE_CHARS or text.count("\n") >= LONG_PASTE_LINES:
            self._paste_n += 1
            self.pastes[self._paste_n] = text
            self.insert(self.chip_for(self._paste_n, text))
        else:
            self.insert(text)

    async def _on_paste(self, event: Paste) -> None:
        event.prevent_default(); event.stop()
        text = event.text or ""
        app = self.app
        single = text.strip().strip('"')
        if not text.strip():
            app.action_paste_image()  # type: ignore[attr-defined]  # image-only clipboard
            return
        if "\n" not in single and os.path.isfile(single) and os.path.splitext(single)[1].lower() in (
                ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf"):
            app.add_attachment(single)  # type: ignore[attr-defined]  # dragged/pasted image path
            return
        self.insert_paste(text)


class Chip(Static):
    """Clickable status-bar chip that runs an app action."""

    def __init__(self, action: str, **kw):
        super().__init__("", **kw)
        self.action = action

    def on_click(self) -> None:
        self.app.handle_action(self.action)  # type: ignore[attr-defined]


class PickerScreen(ModalScreen):
    """A list to choose one value from. Dismisses with the value or None."""

    BINDINGS = [("escape", "dismiss(None)", "Close")]

    def __init__(self, title: str, options: list[tuple[str, str, str]], current: str | None = None):
        super().__init__()
        self.title_text = title
        self.options = options       # (value, label, description)
        self.current = current

    SEARCH_FROM = 12     # longer lists get a search box

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Static(Text(self.title_text, style=f"bold {FG}"), classes="dlg-title")
            if len(self.options) > self.SEARCH_FROM:
                yield Input(placeholder=f"⌕  Search {len(self.options)}", id="picker-search")
            yield OptionList(id="picker")
            yield Static(Text("Type to search · ↑/↓ choose · Enter select · Esc cancel" if
                              len(self.options) > self.SEARCH_FROM else "↑/↓ choose · Enter select · Esc cancel",
                              style=FAINT), classes="dlg-hint")

    def _fill(self, q: str = "") -> None:
        ol = self.query_one(OptionList)
        ol.clear_options()
        words = q.lower().split()
        for value, label, desc in self.options:
            if words and not all(w in f"{label} {desc} {value}".lower() for w in words):
                continue
            t = Text()
            t.append("✓ " if value == self.current else "  ", style=ORANGE)
            t.append(label, style=FG)
            if desc:
                t.append("\n    " + desc, style=DIM)
            ol.add_option(Option(t, id=value))
        if ol.option_count:
            ids = [ol.get_option_at_index(i).id for i in range(ol.option_count)]
            ol.highlighted = ids.index(self.current) if self.current in ids else 0

    def on_mount(self) -> None:
        self._fill()
        box = self.query("#picker-search")
        (box.first() if box else self.query_one(OptionList)).focus()

    @on(Input.Changed, "#picker-search")
    def _search(self, ev: Input.Changed) -> None:
        self._fill(ev.value)

    def on_key(self, ev) -> None:
        if isinstance(self.focused, Input) and ev.key in ("up", "down"):
            ol = self.query_one(OptionList)
            if ol.option_count:
                h = ol.highlighted or 0
                ol.highlighted = max(0, min(ol.option_count - 1, h + (1 if ev.key == "down" else -1)))
            ev.stop()

    @on(Input.Submitted, "#picker-search")
    def _enter(self, ev: Input.Submitted) -> None:
        ol = self.query_one(OptionList)
        if ol.highlighted is not None and ol.option_count:
            self.dismiss(ol.get_option_at_index(ol.highlighted).id)

    @on(OptionList.OptionSelected)
    def chosen(self, ev: OptionList.OptionSelected) -> None:
        self.dismiss(ev.option.id)


class PromptScreen(ModalScreen):
    """Ask for one line of text. Dismisses with the text or None."""

    BINDINGS = [("escape", "dismiss(None)", "Close")]

    def __init__(self, title: str, placeholder: str = "", value: str = ""):
        super().__init__()
        self.title_text, self.placeholder, self.value = title, placeholder, value

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Static(Text(self.title_text, style=f"bold {FG}"), classes="dlg-title")
            yield Input(self.value, placeholder=self.placeholder, id="prompt-in")
            yield Static(Text("Enter OK · Esc cancel", style=FAINT), classes="dlg-hint")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    @on(Input.Submitted)
    def done(self, ev: Input.Submitted) -> None:
        self.dismiss(ev.value.strip() or None)


class NewChatScreen(ModalScreen):
    """Pick a working folder for a new chat. Dismisses with the folder path or None."""

    BINDINGS = [("escape", "dismiss(None)", "Close")]

    def __init__(self, default: str, recent: list[str]):
        super().__init__()
        self.default = default
        self.recent = recent

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Static(Text("New chat", style=f"bold {FG}"), classes="dlg-title")
            yield Static(Text("Working folder (Claude can read and edit files here)", style=DIM))
            yield Input(value=self.default, id="folder")
            if self.recent:
                yield Static(Text("Recent folders", style=DIM), classes="dlg-sub")
                ol = OptionList(id="recent")
                for f in self.recent:
                    ol.add_option(Option(Text(f, style=FG2), id=f))
                yield ol
            yield Static("", id="folder-err")
            yield Static(Text("Enter start · Tab to recent folders · Esc cancel", style=FAINT), classes="dlg-hint")

    def on_mount(self) -> None:
        self.query_one("#folder", Input).focus()

    def _finish(self, path: str) -> None:
        path = os.path.expandvars(os.path.expanduser(path.strip().strip('"')))
        if not os.path.isdir(path):
            self.query_one("#folder-err", Static).update(Text(f"Folder not found: {path}", style=ORANGE))
            return
        self.dismiss(os.path.abspath(path))

    @on(Input.Submitted, "#folder")
    def submitted(self, ev: Input.Submitted) -> None:
        self._finish(ev.value)

    @on(OptionList.OptionSelected, "#recent")
    def chosen(self, ev: OptionList.OptionSelected) -> None:
        self._finish(ev.option.id or "")


def _short_input(tool: str, inp: dict) -> str:
    for key in ("command", "file_path", "notebook_path", "url", "query", "pattern", "skill", "prompt", "plan"):
        v = inp.get(key)
        if v:
            s = str(v)
            return s if len(s) < 600 else s[:600] + " …"
    s = json.dumps(inp, ensure_ascii=False)
    return s if len(s) < 400 else s[:400] + " …"


class PermissionCard(Vertical):
    """Inline permission prompt, like the desktop app's Allow / Deny card."""

    def __init__(self, chat, perm: dict):
        super().__init__(classes="permcard")
        self.chat = chat
        self.perm = perm
        self.answers: dict[str, str] = {}

    def compose(self) -> ComposeResult:
        p = self.perm
        tool = p.get("display_name") or p.get("tool_name", "tool")
        inp = p.get("input") or {}
        if p.get("tool_name") == "AskUserQuestion":
            yield Static(Text("Claude has a question", style=f"bold {FG}"))
            for qi, q in enumerate(inp.get("questions") or []):
                yield Static(Text(q.get("question", ""), style=FG2), classes="perm-q")
                with Horizontal(classes="perm-btns"):
                    for oi, o in enumerate(q.get("options") or []):
                        yield Button(o.get("label", "?"), id=f"q{qi}_{oi}", classes="opt")
            with Horizontal(classes="perm-btns"):
                yield Button("Skip", id="deny", classes="deny")
            return
        if p.get("tool_name") == "ExitPlanMode":
            yield Static(Text("Ready to leave plan mode and start working?", style=f"bold {FG}"))
            yield Static(Text(_short_input(tool, inp), style=FG2), classes="perm-detail")
        else:
            head = Text.assemble(("Allow ", FG), (tool, f"bold {FG}"), ("?", FG))
            if p.get("description"):
                head.append("  " + str(p["description"]), style=DIM)
            yield Static(head)
            d = tool_diff(p.get("tool_name", ""), inp)
            if d is not None:
                yield Static(Text(str(inp.get("file_path") or inp.get("notebook_path") or ""), style=DIM))
                yield Static(d, classes="perm-detail")
            else:
                yield Static(Text(_short_input(tool, inp), style=FG2), classes="perm-detail")
            if p.get("decision_reason"):
                yield Static(Text(str(p["decision_reason"]), style=FAINT))
        with Horizontal(classes="perm-btns"):
            yield Button("Allow once  (y)", id="allow", classes="allow")
            if p.get("permission_suggestions"):
                yield Button("Always allow  (a)", id="always", classes="always")
            yield Button("Deny  (n)", id="deny", classes="deny")

    def decide(self, choice: str) -> None:
        p = self.perm
        inp = p.get("input") or {}
        if choice == "deny":
            resp = {"behavior": "deny", "message": "The user denied this request."}
        else:
            resp = {"behavior": "allow", "updatedInput": inp}
            if choice == "always" and p.get("permission_suggestions"):
                resp["updatedPermissions"] = p["permission_suggestions"]
        self.app.answer_permission(self.chat, p, resp)  # type: ignore[attr-defined]

    def on_button_pressed(self, ev: Button.Pressed) -> None:
        ev.stop()
        bid = ev.button.id or ""
        if bid.startswith("q"):
            qi, oi = (int(x) for x in bid[1:].split("_"))
            qs = (self.perm.get("input") or {}).get("questions") or []
            q = qs[qi]
            self.answers[q.get("question", str(qi))] = (q.get("options") or [])[oi].get("label", "")
            for b in self.query(Button):
                if b.id and b.id.startswith(f"q{qi}_"):
                    b.variant = "primary" if b.id == bid else "default"
            if len(self.answers) >= len(qs):
                inp = dict(self.perm.get("input") or {})
                inp["answers"] = self.answers
                self.app.answer_permission(self.chat, self.perm,  # type: ignore[attr-defined]
                                           {"behavior": "allow", "updatedInput": inp})
            return
        self.decide(bid)


class AttachScreen(ModalScreen):
    """Browse for a file to attach. Dismisses with a path or None."""

    BINDINGS = [("escape", "dismiss(None)", "Close")]

    def __init__(self, start: str):
        super().__init__()
        self.dir = start if os.path.isdir(start) else os.path.expanduser("~")

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Static(Text("Attach a file", style=f"bold {FG}"), classes="dlg-title")
            yield Static(Text("Images, PDFs and text files are sent to Claude. Type a path or browse.", style=DIM))
            yield Input(value=self.dir + os.sep, id="path")
            yield OptionList(id="files")
            yield Static("", id="attach-err")
            yield Static(Text("Enter open/attach · Tab to list · Esc cancel", style=FAINT), classes="dlg-hint")

    def on_mount(self) -> None:
        self._list()
        self.query_one("#path", Input).focus()

    def _list(self) -> None:
        ol = self.query_one("#files", OptionList)
        ol.clear_options()
        ol.add_option(Option(Text("..  (up)", style=DIM), id=".."))
        try:
            entries = sorted(os.scandir(self.dir), key=lambda e: (not e.is_dir(), e.name.lower()))
        except OSError as e:
            self.query_one("#attach-err", Static).update(Text(str(e), style=ORANGE))
            return
        for e in entries[:400]:
            if e.name.startswith("."):
                continue
            ol.add_option(Option(Text(e.name + ("/" if e.is_dir() else ""), style=FG2 if e.is_dir() else FG),
                                 id=e.path))
        self.query_one("#path", Input).value = self.dir.rstrip("\\/") + os.sep

    def _go(self, path: str) -> None:
        path = os.path.expandvars(os.path.expanduser(path.strip().strip('"')))
        if path == "..":
            path = os.path.dirname(self.dir.rstrip("\\/")) or self.dir
        if os.path.isdir(path):
            self.dir = os.path.abspath(path)
            self._list()
        elif os.path.isfile(path):
            self.dismiss(os.path.abspath(path))
        else:
            self.query_one("#attach-err", Static).update(Text(f"Not found: {path}", style=ORANGE))

    @on(Input.Submitted, "#path")
    def submitted(self, ev: Input.Submitted) -> None:
        self._go(ev.value)

    @on(OptionList.OptionSelected, "#files")
    def chosen(self, ev: OptionList.OptionSelected) -> None:
        self._go(ev.option.id or "")


class TextScreen(ModalScreen):
    """Scrollable read-only text (diffs, skill lists)."""

    BINDINGS = [("escape", "dismiss(None)", "Close"), ("q", "dismiss(None)", "Close")]

    def __init__(self, title: str, body: Text, actions: list[tuple[str, str]] | None = None):
        super().__init__()
        self.title_text, self.body, self.actions = title, body, actions or []

    def compose(self) -> ComposeResult:
        from textual.containers import VerticalScroll
        with Vertical(classes="dialog wide"):
            yield Static(Text(self.title_text, style=f"bold {FG}"), classes="dlg-title")
            with VerticalScroll(classes="textbody"):
                yield Static(self.body)
            if self.actions:
                with Horizontal(classes="perm-btns"):
                    for aid, label in self.actions:
                        yield Button(label, id=aid, classes="opt")
            yield Static(Text("Esc close", style=FAINT), classes="dlg-hint")

    def on_button_pressed(self, ev: Button.Pressed) -> None:
        ev.stop()
        self.dismiss(ev.button.id)
