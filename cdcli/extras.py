"""Attachments, clipboard images, external windows and diff rendering."""
from __future__ import annotations

import base64
import difflib
import json
import sys
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import time
import webbrowser

from rich.text import Text

from .fmt import DIM, FAINT, FG2

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".webp": "image/webp"}
MAX_IMAGE = 5 * 1024 * 1024
MAX_PDF = 30 * 1024 * 1024
MAX_TEXT = 256 * 1024
from .fmt import TABLE as _T
ADD = _T.get("#5fb87a", "#5fb87a")
DEL = _T.get("#e5675f", "#e5675f")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# --------------------------------------------------------------- attachments
def make_attachment(path: str) -> dict:
    """Content block for a file. Raises ValueError with a readable reason."""
    path = os.path.abspath(os.path.expandvars(os.path.expanduser(path.strip().strip('"'))))
    if not os.path.isfile(path):
        raise ValueError(f"not a file: {path}")
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    size = os.path.getsize(path)
    if ext in IMAGE_TYPES:
        if size > MAX_IMAGE:
            raise ValueError(f"{name} is over 5 MB")
        data = base64.b64encode(open(path, "rb").read()).decode()
        return {"name": name, "path": path, "block": {"type": "image", "source": {
            "type": "base64", "media_type": IMAGE_TYPES[ext], "data": data}}}
    if ext == ".pdf":
        if size > MAX_PDF:
            raise ValueError(f"{name} is over 30 MB")
        data = base64.b64encode(open(path, "rb").read()).decode()
        return {"name": name, "path": path, "block": {"type": "document", "source": {
            "type": "base64", "media_type": "application/pdf", "data": data}, "title": name}}
    raw = open(path, "rb").read(MAX_TEXT + 1)
    if b"\0" in raw[:8192]:
        # binary: let Claude open it with its own tools
        return {"name": name, "path": path, "block": {"type": "text", "text": f"Attached file: {path}"}}
    text = raw[:MAX_TEXT].decode("utf-8", "replace")
    note = "\n[truncated: file is larger than 256 KB; read the rest with the Read tool]" if len(raw) > MAX_TEXT else ""
    return {"name": name, "path": path, "block": {"type": "text",
            "text": f'<attached_file path="{path}">\n{text}{note}\n</attached_file>'}}


def clipboard_image() -> str | None:
    """Save the clipboard image (if any) to a temp PNG and return its path."""
    out = os.path.join(tempfile.gettempdir(), f"claude-paste-{int(time.time() * 1000)}.png")
    if os.name != "nt":
        cmds = ([["pngpaste", out]] if shutil.which("pngpaste") else []) + \
               ([["sh", "-c", f'wl-paste --type image/png > "{out}"']] if shutil.which("wl-paste") else []) + \
               ([["sh", "-c", f'xclip -selection clipboard -t image/png -o > "{out}"']] if shutil.which("xclip") else [])
        for c in cmds:
            try:
                subprocess.run(c, capture_output=True, timeout=10)
            except Exception:
                continue
            if os.path.isfile(out) and os.path.getsize(out) > 0:
                return out
        return None
    ps = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
          "$i=[System.Windows.Forms.Clipboard]::GetImage(); if($i){$i.Save($env:CDCLI_OUT,"
          "[System.Drawing.Imaging.ImageFormat]::Png); 'ok'} else {"
          "$f=[System.Windows.Forms.Clipboard]::GetFileDropList(); if($f.Count){'file:'+$f[0]}}")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, text=True,
                           timeout=15, env={**os.environ, "CDCLI_OUT": out}, creationflags=NOWIN)
    except Exception:
        return None
    o = r.stdout.strip()
    if o == "ok" and os.path.isfile(out):
        return out
    if o.startswith("file:"):
        return o[5:]
    return None


def clipboard_text() -> str | None:
    """Full clipboard text (all lines), or None."""
    if os.name != "nt":
        for c in (["pbpaste"], ["wl-paste", "--no-newline"], ["xclip", "-selection", "clipboard", "-o"]):
            if shutil.which(c[0]):
                try:
                    r = subprocess.run(c, capture_output=True, timeout=10)
                    return r.stdout.decode("utf-8", "replace") or None
                except Exception:
                    continue
        return None
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"],
                           capture_output=True, timeout=15, creationflags=NOWIN)
    except Exception:
        return None
    t = r.stdout.decode("utf-8", "replace")
    if t.endswith("\r\n"):
        t = t[:-2]
    return t or None


# ------------------------------------------------------------ outside world
def open_console(args: list[str], cwd: str, title: str = "Claude", local: str | None = None,
                 env: dict | None = None) -> subprocess.Popen | None:
    """Run the interactive claude CLI in its own console window (on the local model when `local`)."""
    exe = shutil.which("claude")
    if not exe:
        return None
    env = dict(env or os.environ)
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        env.pop(k, None)
    if local:                        # a local model value, e.g. "local:ollama:qwen3:8b"
        from . import local_model
        env = local_model.env(env, local)
        args = [*args, *local_model.cli_args(local)]
    if os.name == "nt":
        wt = shutil.which("wt")
        if wt:
            return subprocess.Popen([wt, "-w", "new", "--title", title, "-d", cwd, exe, *args], cwd=cwd, env=env)
        return subprocess.Popen([exe, *args], cwd=cwd, env=env,
                                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    import shlex
    line = f"cd {shlex.quote(cwd)} && {shlex.quote(exe)} " + " ".join(shlex.quote(a) for a in args)
    if sys.platform == "darwin":
        script = f'tell application "Terminal" to do script {json.dumps(line)}'
        return subprocess.Popen(["osascript", "-e", script, "-e", 'tell application "Terminal" to activate'], env=env)
    for term in (["x-terminal-emulator", "-e"], ["gnome-terminal", "--"], ["konsole", "-e"], ["xterm", "-e"]):
        if shutil.which(term[0]):
            return subprocess.Popen([*term, "sh", "-c", line], cwd=cwd, env=env)
    return None


_TOAST_PS = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$x = $t.GetElementsByTagName('text')
$x.Item(0).AppendChild($t.CreateTextNode($env:CDCLI_T)) > $null
$x.Item(1).AppendChild($t.CreateTextNode($env:CDCLI_B)) > $null
$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show([Windows.UI.Notifications.ToastNotification]::new($t))
"""


def toast(title: str, body: str) -> bool:
    """Desktop notification (Windows toast, macOS Notification Center, Linux notify-send)."""
    try:
        if os.name == "nt":
            ps = shutil.which("powershell") or shutil.which("pwsh")
            if not ps:
                return False
            subprocess.Popen([ps, "-NoProfile", "-NonInteractive", "-Command", _TOAST_PS],
                             env=dict(os.environ, CDCLI_T=title, CDCLI_B=body), stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        elif sys.platform == "darwin":
            subprocess.Popen(["osascript", "-e", "on run argv", "-e",
                              "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run",
                              title, body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif shutil.which("notify-send"):
            subprocess.Popen(["notify-send", title, body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            return False
        return True
    except OSError:
        return False


def open_target(target: str) -> None:
    if re.match(r"https?://", target):
        webbrowser.open(target)
    elif os.name == "nt":
        os.startfile(target)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", target])


URL_RE = re.compile(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(?::\d+)?[^\s)\]>'\"`]*")


def find_urls(text: str) -> list[str]:
    return list(dict.fromkeys(u.rstrip(".,;") for u in URL_RE.findall(text or "")))


# --------------------------------------------------------------------- diffs
def diff_lines(old: str, new: str, context: int = 2, limit: int = 120) -> Text:
    t = Text()
    n = 0
    for line in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=context):
        if line.startswith(("---", "+++")):
            continue
        if n >= limit:
            t.append("… more lines\n", style=FAINT)
            break
        n += 1
        if line.startswith("@@"):
            t.append(line + "\n", style=DIM)
        elif line.startswith("+"):
            t.append(line + "\n", style=f"{ADD}")
        elif line.startswith("-"):
            t.append(line + "\n", style=f"{DEL}")
        else:
            t.append(line + "\n", style=FAINT)
    t.rstrip()
    return t


def tool_diff(name: str, inp: dict) -> Text | None:
    """Coloured diff for file-editing tools, None for everything else."""
    if name == "Edit":
        return diff_lines(inp.get("old_string", ""), inp.get("new_string", ""))
    if name == "MultiEdit":
        t = Text()
        for e in inp.get("edits") or []:
            t.append_text(diff_lines(e.get("old_string", ""), e.get("new_string", "")))
            t.append("\n")
        return t
    if name == "Write":
        lines = str(inp.get("content", "")).splitlines()
        t = Text()
        for l in lines[:60]:
            t.append("+" + l + "\n", style=ADD)
        if len(lines) > 60:
            t.append(f"… {len(lines) - 60} more lines\n", style=FAINT)
        t.rstrip()
        return t
    if name == "NotebookEdit":
        return diff_lines("", str(inp.get("new_source", "")))
    return None


def hunks_text(file_hunks: dict) -> Text:
    t = Text()
    for h in file_hunks.get("hunks") or []:
        t.append(f"@@ -{h.get('oldStart')},{h.get('oldLines')} +{h.get('newStart')},{h.get('newLines')} @@\n", style=DIM)
        for l in h.get("lines") or []:
            style = ADD if l.startswith("+") else DEL if l.startswith("-") else FG2
            t.append(l + "\n", style=style)
    t.rstrip()
    return t
