"""Local, real data sources: Claude desktop session store, Claude Code config, git.

Nothing here ever returns or logs credential values. The credentials file is only
read for non-secret identifiers (account/org uuid, plan) and, in usage.py, the
bearer token that is sent exclusively to api.anthropic.com.
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

HOME = Path.home()
CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude")
CLAUDE_JSON = CLAUDE_DIR / ".claude.json" if os.environ.get("CLAUDE_CONFIG_DIR") else HOME / ".claude.json"
CREDS = CLAUDE_DIR / ".credentials.json"
LOCAL = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData" / "Local"))
ROAMING = Path(os.environ.get("APPDATA", HOME / "AppData" / "Roaming"))


def _read_json(p: Path):
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


DEMO = bool(os.environ.get("CDCLI_DEMO"))
PROFILE = bool(os.environ.get("CDCLI_PROFILE_SET"))   # an extra account profile (Settings › Account)


def desktop_data_dirs() -> list[Path]:
    """Candidate Claude desktop app data roots (MSIX build first, then classic)."""
    if DEMO or PROFILE:                 # the desktop app belongs to the default account
        return []
    out: list[Path] = []
    out += [Path(p) for p in glob.glob(str(LOCAL / "Claude-Data" / "claude_*"))]
    out += [ROAMING / "Claude", LOCAL / "Claude-3p",
            HOME / "Library" / "Application Support" / "Claude",     # macOS
            HOME / ".config" / "Claude"]                             # Linux
    return [p for p in out if (p / "claude-code-sessions").is_dir()]


@dataclass
class Identity:
    account_uuid: str | None = None
    org_uuid: str | None = None
    plan: str | None = None          # "pro", "max", ...
    display_name: str | None = None
    token_expires_at: int | None = None
    error: str | None = None


def identity() -> Identity:
    if DEMO:
        return Identity(account_uuid="demo", org_uuid="demo", plan="max", display_name="Ada Lovelace")
    ident = Identity()
    creds = _read_json(CREDS)
    if not creds or "claudeAiOauth" not in creds:
        ident.error = "no claude.ai OAuth login in ~/.claude/.credentials.json"
    else:
        o = creds["claudeAiOauth"]
        ident.account_uuid = o.get("accountUuid")
        ident.org_uuid = o.get("organizationUuid")
        ident.plan = o.get("subscriptionType")
        ident.token_expires_at = o.get("expiresAt")
    cj = _read_json(CLAUDE_JSON) or {}
    acct = cj.get("oauthAccount") or {}
    ident.display_name = acct.get("displayName")
    if not ident.account_uuid:
        ident.account_uuid = acct.get("accountUuid")
        ident.org_uuid = acct.get("organizationUuid")
    return ident


@dataclass
class Session:
    id: str
    title: str
    cwd: str
    cli_session_id: str | None
    model: str | None
    effort: str | None
    permission_mode: str | None
    last_activity: int
    last_focused: int
    archived: bool
    remote_eligible: bool = False
    steered_remote: bool = False
    raw_path: str = ""
    local: bool = False          # started from this terminal app (not in the desktop store)

    @property
    def group(self) -> str:
        base = os.path.basename(self.cwd.rstrip("\\/")) or self.cwd
        return re.sub(r"[^A-Za-z0-9_.-]", "-", base)

    @property
    def parent_folder(self) -> str:
        return os.path.basename(os.path.dirname(self.cwd.rstrip("\\/")))


def load_sessions(ident: Identity) -> tuple[list[Session], str | None]:
    """Desktop Code-tab sessions for the signed-in account (falls back to all)."""
    store = load_store()
    local = local_sessions(store)
    desk, err = _desktop_sessions(ident)
    out = desk + local
    mode = _app_pref("show_cli_sessions", "auto")
    if mode == "on" or (mode == "auto" and not desktop_data_dirs()):
        taken = {s.cli_session_id for s in out if s.cli_session_id}
        out += [s for s in cli_sessions() if s.cli_session_id not in taken]
        err = None if out else "No chats yet: press Ctrl+N to start one."
    apply_overrides(out, store)
    return out, (err if not out else None)


def _app_pref(key: str, default):
    j = _read_json(Path(os.environ.get("CDCLI_HOME") or HOME / ".claude-desktop-cli") / "config.json") or {}
    return j.get(key, default)


_cli_cache: dict[str, tuple[float, "Session | None"]] = {}


def cli_sessions(limit: int = 80) -> list["Session"]:
    """Chats started with the `claude` CLI (~/.claude/projects/*/<id>.jsonl), newest first."""
    files = glob.glob(str(CLAUDE_DIR / "projects" / "*" / "*.jsonl"))
    try:
        files.sort(key=os.path.getmtime, reverse=True)
    except OSError:
        pass
    out: list[Session] = []
    for f in files[: limit * 2]:
        try:
            mt = os.path.getmtime(f)
        except OSError:
            continue
        hit = _cli_cache.get(f)
        if hit and hit[0] == mt:
            s = hit[1]
        else:
            s = _cli_session(Path(f), mt)
            _cli_cache[f] = (mt, s)
        if s:
            out.append(s)
        if len(out) >= limit:
            break
    return out


def _cli_session(path: Path, mtime: float) -> "Session | None":
    cwd, title, summary, model = None, None, None, None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i > 400:
                    break
                try:
                    j = json.loads(line)
                except Exception:
                    continue
                if j.get("type") == "summary" and j.get("summary"):
                    summary = j["summary"]
                if j.get("isSidechain"):
                    return None
                cwd = cwd or j.get("cwd")
                msg = j.get("message") or {}
                if j.get("type") == "assistant" and not model:
                    model = msg.get("model")
                if j.get("type") == "user" and not title and not j.get("isMeta"):
                    c = msg.get("content")
                    text = c if isinstance(c, str) else " ".join(
                        b.get("text", "") for b in (c or []) if isinstance(b, dict) and b.get("type") == "text")
                    text = re.sub(r"<[^>]+>.*?</[^>]+>", "", text or "", flags=re.S).strip()
                    if text and not text.startswith("<"):
                        title = text.splitlines()[0][:70]
                if cwd and title and model:
                    break
        # titles are appended as the chat goes on: the newest custom/AI title near the end wins
        size = path.stat().st_size
        with open(path, "rb") as fb:
            fb.seek(max(0, size - 256 * 1024))
            tail = fb.read().decode("utf-8", "replace")
        named = None
        for m in re.finditer(r'"type":"(custom-title|ai-title)","(?:customTitle|aiTitle)":"((?:[^"\\]|\\.)*)"', tail):
            if m.group(1) == "custom-title" or not (named and named[0] == "custom-title"):
                named = (m.group(1), json.loads('"' + m.group(2) + '"'))
        if named:
            summary = named[1]
    except OSError:
        return None
    if not (title or summary) or not cwd:
        return None
    ms = int(mtime * 1000)
    return Session(id="cli_" + path.stem, title=summary or title, cwd=cwd, cli_session_id=path.stem,
                   model=None, effort=None, permission_mode=None, last_activity=ms, last_focused=0,
                   archived=False)


def _desktop_sessions(ident: Identity) -> tuple[list[Session], str | None]:
    roots = desktop_data_dirs()
    if not roots:
        return [], "Claude desktop session store not found"
    files: list[str] = []
    for r in roots:
        base = r / "claude-code-sessions"
        if ident.account_uuid and (base / ident.account_uuid).is_dir():
            sub = base / ident.account_uuid
            if ident.org_uuid and (sub / ident.org_uuid).is_dir():
                sub = sub / ident.org_uuid
            files += glob.glob(str(sub / "**" / "local_*.json"), recursive=True)
    if not files:
        for r in roots:
            files += glob.glob(str(r / "claude-code-sessions" / "**" / "local_*.json"), recursive=True)
    out: list[Session] = []
    for f in files:
        j = _read_json(Path(f))
        if not j:
            continue
        out.append(Session(
            id=j.get("sessionId", os.path.basename(f)),
            title=j.get("title") or "Untitled",
            cwd=j.get("cwd") or "",
            cli_session_id=j.get("lastAssistantCliSessionId") or j.get("cliSessionId"),
            model=j.get("model"),
            effort=j.get("effort"),
            permission_mode=j.get("permissionMode"),
            last_activity=int(j.get("lastActivityAt") or j.get("createdAt") or 0),
            last_focused=int(j.get("lastFocusedAt") or 0),
            archived=bool(j.get("isArchived")),
            remote_eligible=bool(j.get("remoteControlAutoEligible")),
            steered_remote=bool(j.get("steeredByRemoteClient")),
            raw_path=f,
        ))
    return [s for s in out if not s.archived], None


# ---------------------------------------------------------------------------
# Chats started from this terminal app, plus per-session setting overrides.
# Kept in our own file: the desktop app's session store is never written.
STORE = (CLAUDE_DIR / "cdcli-chats.json" if PROFILE else      # each profile keeps its own chat list
         Path(os.environ.get("CDCLI_HOME") or HOME / ".claude-desktop-cli") / "chats.json")


def load_store() -> dict:
    j = _read_json(STORE) or {}
    j.setdefault("chats", {})
    j.setdefault("overrides", {})
    j.setdefault("defaults", {})
    return j


def save_store(store: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=1)
    os.replace(tmp, STORE)


def local_sessions(store: dict) -> list["Session"]:
    out = []
    for cid, c in store["chats"].items():
        if c.get("archived"):
            continue
        out.append(Session(
            id=cid, title=c.get("title") or "New chat", cwd=c.get("cwd") or str(HOME),
            cli_session_id=c.get("cli_session_id"), model=c.get("model"), effort=c.get("effort"),
            permission_mode=c.get("permission_mode"),
            last_activity=int(c.get("last_activity") or c.get("created") or 0),
            last_focused=int(c.get("last_focused") or 0), archived=False, local=True))
    return out


def apply_overrides(sessions: list["Session"], store: dict) -> None:
    for s in sessions:
        o = store["overrides"].get(s.id) or {}
        for k in ("model", "effort", "permission_mode", "title", "cli_session_id"):
            if o.get(k):
                setattr(s, k, o[k])
        if o.get("last_activity"):
            s.last_activity = max(s.last_activity, int(o["last_activity"]))


def remote_control_enabled() -> tuple[bool | None, str]:
    for r in desktop_data_dirs():
        j = _read_json(r / "remote-control-state.json")
        if j is not None:
            return bool(j.get("identities")), "remote-control-state.json"
    return None, "remote-control state file not found"


def find_transcript(cli_session_id: str | None) -> Path | None:
    if not cli_session_id:
        return None
    hits = glob.glob(str(CLAUDE_DIR / "projects" / "*" / f"{cli_session_id}.jsonl"))
    return Path(hits[0]) if hits else None


def git_branch(cwd: str) -> tuple[str | None, str]:
    if not cwd or not os.path.isdir(cwd):
        return None, "folder missing"
    try:
        r = subprocess.run(["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"],
                           capture_output=True, text=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0:
            return r.stdout.strip(), ""
        return None, "not a git repo"
    except Exception as e:  # git missing etc.
        return None, type(e).__name__
