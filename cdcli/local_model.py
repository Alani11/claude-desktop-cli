"""Local AI models (any Anthropic-compatible server on this PC) and chat handoff.

Backends found automatically:
  colibri     ~/colibri (http://127.0.0.1:8000)
  LM Studio   `lms` CLI; port from `lms server status`; chat models from `lms ls --json`
  Ollama      http://127.0.0.1:11434 (`ollama serve`); models from /api/tags
  custom      any URL in ~/.claude-desktop-cli/config.json -> "local_endpoints":
              [{"name": "My box", "base_url": "http://host:port", "models": ["id"], "token": "..."}]
              ("token_env": "VAR" instead of "token" reads the key from that environment variable)
All of them must answer Anthropic's POST /v1/messages (colibri, LM Studio 0.4+, Ollama 0.14+ do).

A model is picked with the value "local:<backend>:<model id>" ("local:qwen4" = colibri, kept
for old chats). Claude Code then runs against that server via ANTHROPIC_BASE_URL.

A chat moves between Claude and a local model as a *copy*: `handoff()` writes a new
transcript next to the original, cleaned for the target, and returns its session id.
The original transcript is never modified, so you can always go back to it.

CLI:  python -m cdcli.local_model list | status <value> | start <value>
      python -m cdcli.local_model handoff <session-id> local|claude
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path

HOME = Path.home()
COLI = HOME / "colibri" / "c" / "coli"
LMS = shutil.which("lms") or str(HOME / ".lmstudio" / "bin" / ("lms.exe" if os.name == "nt" else "lms"))
VALUE = "local:qwen4"                      # legacy value: colibri's default model
BUDGET_TOKENS = 24000                      # fallback history budget on handoff
TOOL_RESULT_CHARS = 4000
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
KEEP_TYPES = ("user", "assistant")
APP_DIR = Path(os.environ.get("CDCLI_HOME") or HOME / ".claude-desktop-cli")
LINKS = (Path(os.environ["CLAUDE_CONFIG_DIR"]) / "cdcli-handoffs.json" if os.environ.get("CDCLI_PROFILE_SET")
         else APP_DIR / "handoffs.json")  # local copy id -> {origin, base}
LABEL = "Local model"                      # generic label (picker shows the real model name)
DESC = "Runs on this PC: private, offline"


@dataclass
class Model:
    value: str          # local:<backend>:<id>
    backend: str        # colibri | lmstudio | ollama | custom:<name>
    model_id: str
    label: str
    base_url: str
    ctx: int = 32768
    token: str = "local"
    running: bool = False
    note: str = ""
    remote: bool = False   # a provider on the internet, not this PC


def _http_json(url: str, timeout: float = 2.0, data: bytes | None = None):
    req = urllib.request.Request(url, data=data, headers={"content-type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace") or "null")


def _run(args: list[str], timeout: int = 20) -> str:
    try:
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=NOWIN)
        return (r.stdout + r.stderr).strip()
    except Exception:
        return ""


def is_local(model: str | None) -> bool:
    return bool(model) and model.startswith("local:")


def _cfg() -> dict:
    try:
        return json.loads((APP_DIR / "config.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


# ------------------------------------------------------------------ discovery
def _colibri() -> list[Model]:
    if not COLI.is_file():
        return []
    base = "http://127.0.0.1:8000"
    try:
        data = _http_json(base + "/v1/models", 1.0)
        ms = [(m["id"], int(m.get("context_length") or 65536)) for m in data.get("data") or []]
        running = True
    except Exception:
        ms, running = [("qwen4-35b-a3b-colibri", 65536)], False
    return [Model(f"local:colibri:{mid}", "colibri", mid, f"{mid} · colibri", base, ctx, "colibri", running)
            for mid, ctx in ms]


def _lms_port() -> int:
    m = re.search(r"port (\d+)", _run([LMS, "server", "status"], 15))
    return int(m.group(1)) if m else 1234


def lmstudio_models(listing: list[dict], port: int, loaded: set[str]) -> list[Model]:
    """Chat models from `lms ls --json` (embedding models can't chat)."""
    out = []
    for m in listing:
        if m.get("type") != "llm":
            continue
        key = m.get("modelKey") or m.get("path")
        out.append(Model(f"local:lmstudio:{key}", "lmstudio", key, f"{m.get('displayName') or key} · LM Studio",
                         f"http://127.0.0.1:{port}", int(m.get("maxContextLength") or 32768), "lmstudio",
                         key in loaded, "" if key in loaded else "loads on first use"))
    return out


def _lmstudio() -> list[Model]:
    if not os.path.isfile(LMS):
        return []
    try:
        listing = json.loads(_run([LMS, "ls", "--json"], 20) or "[]")
    except ValueError:
        return []
    port = _lms_port()
    try:
        loaded = {m["id"] for m in _http_json(f"http://127.0.0.1:{port}/v1/models", 1.0).get("data") or []}
    except Exception:
        loaded = set()
    return lmstudio_models(listing, port, loaded)


def _ollama() -> list[Model]:
    base = "http://127.0.0.1:11434"
    try:
        tags = _http_json(base + "/api/tags", 0.5).get("models") or []
        running = True
    except Exception:
        if not shutil.which("ollama"):
            return []
        tags = [{"name": l.split()[0]} for l in _run(["ollama", "list"]).splitlines()[1:] if l.strip()]
        running = False
    return [Model(f"local:ollama:{t['name']}", "ollama", t["name"], f"{t['name']} · Ollama", base, 32768, "ollama",
                  running) for t in tags if "embed" not in t["name"]]


# ------------------------------------------------------------ provider keys
KEYS = APP_DIR / "keys.json"                  # API keys by endpoint name; never in config.json
MODEL_CACHE = APP_DIR / "models-cache.json"   # last full list, so the picker is full at startup


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Windows DPAPI: only this Windows user on this PC can decrypt."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    crypt = ctypes.windll.crypt32
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(dst)):
        raise OSError("Windows could not encrypt or decrypt the key")
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.pbData)


def _read_json(p: Path) -> dict:
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
        return j if isinstance(j, dict) else {}
    except Exception:
        return {}


def save_key(name: str, key: str) -> None:
    import base64
    j = _read_json(KEYS)
    if os.name == "nt":
        j[name] = "dpapi:" + base64.b64encode(_dpapi(key.encode("utf-8"), True)).decode()
    else:   # ponytail: plain text in a 0600 file off Windows; use token_env for anything stricter
        j[name] = "plain:" + base64.b64encode(key.encode("utf-8")).decode()
    KEYS.parent.mkdir(parents=True, exist_ok=True)
    KEYS.write_text(json.dumps(j, indent=1), encoding="utf-8")
    try:
        os.chmod(KEYS, 0o600)
    except OSError:
        pass


def delete_key(name: str) -> None:
    j = _read_json(KEYS)
    if j.pop(name, None) is not None:
        KEYS.write_text(json.dumps(j, indent=1), encoding="utf-8")


def load_key(name: str) -> str:
    import base64
    v = _read_json(KEYS).get(name) or ""
    try:
        kind, b = v.split(":", 1)
        raw = base64.b64decode(b)
        return (_dpapi(raw, False) if kind == "dpapi" else raw).decode("utf-8")
    except Exception:
        return ""


def endpoint_token(e: dict) -> str:
    """The key for an endpoint: token_env, then the saved key, then a plain "token"."""
    if e.get("token_env"):
        v = os.environ.get(e["token_env"], "")
        if not v and os.name == "nt":   # set with setx after this terminal opened: read it from the registry
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                    v = str(winreg.QueryValueEx(k, e["token_env"])[0])
            except OSError:
                v = ""
        return v
    return load_key(e.get("name") or "") or e.get("token") or ""


def is_remote(base: str) -> bool:
    host = re.sub(r"^https?://", "", base).split("/")[0].split(":")[0].lower()
    return host not in ("127.0.0.1", "localhost", "::1", "0.0.0.0") and not host.startswith(("192.168.", "10."))


def remote_models(base: str, token: str, timeout: float = 10.0) -> list[tuple[str, int]]:
    """Every chat model a server lists at GET /v1/models: (id, context tokens)."""
    req = urllib.request.Request(base.rstrip("/") + "/v1/models", headers={
        "authorization": f"Bearer {token}", "x-api-key": token, "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8", "replace") or "{}").get("data") or []
    out = []
    for m in data:
        mid = m.get("id") or ""
        if not mid or m.get("supports_image_generation") or m.get("supports_embeddings") or "embed" in mid:
            continue
        ctx = m.get("context_window_tokens") or m.get("context_length") or m.get("max_input_tokens") or 0
        out.append((mid, int(ctx or 0)))
    return out


def check_provider(base: str, token: str, model: str) -> str | None:
    """Send a 1-token message the way chats will. None = works, else the reason it doesn't."""
    body = json.dumps({"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "hi"}]}).encode()
    req = urllib.request.Request(base.rstrip("/") + "/v1/messages", data=body, headers={
        "content-type": "application/json", "authorization": f"Bearer {token}", "x-api-key": token,
        "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.loads(r.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        if e.code == 404:
            return ("This URL has no Anthropic /v1/messages endpoint. Chats need an Anthropic-compatible URL "
                    "(OpenAI-only APIs don't work here).")
        return f"HTTP {e.code}: {detail}"
    except Exception as e:
        return f"Can't reach {base}: {e}"
    return None if j.get("type") == "message" or "content" in j else f"Unexpected reply: {str(j)[:200]}"


def _endpoint(name: str) -> dict | None:
    return next((e for e in _cfg().get("local_endpoints") or [] if (e.get("name") or "custom") == name), None)


def _custom() -> list[Model]:
    out = []
    known = {m["value"]: m for m in _read_json(MODEL_CACHE).get("models") or []}
    for e in _cfg().get("local_endpoints") or []:
        name, base = e.get("name") or "custom", (e.get("base_url") or "").rstrip("/")
        if not base:
            continue
        remote, default_ctx = is_remote(base), int(e.get("context") or 32768)
        if e.get("models"):          # a fixed list in config wins
            ids, ok = [(mid, 0) for mid in e["models"]], True
        else:
            try:
                ids, ok = remote_models(base, endpoint_token(e)), True
            except Exception:        # offline or key problem: keep showing what it listed last time
                prefix = f"local:custom:{name}:"
                ids = [(v[len(prefix):], int(m.get("ctx") or 0)) for v, m in known.items() if v.startswith(prefix)]
                ok = False
        listed = {mid for mid, _ in ids}
        ids += [(mid, 0) for mid in e.get("extra_models") or [] if mid not in listed]   # added by hand
        for mid, ctx in ids:
            out.append(Model(f"local:custom:{name}:{mid}", f"custom:{name}", mid, f"{mid} · {name}", base,
                             ctx or default_ctx, "", ok, "" if ok else "not reachable right now", remote))
    return out


def _save_cache(found: list[Model]) -> None:
    rows = [{"value": m.value, "backend": m.backend, "model_id": m.model_id, "label": m.label,
             "base_url": m.base_url, "ctx": m.ctx, "remote": m.remote} for m in found]   # never the key
    try:
        MODEL_CACHE.parent.mkdir(parents=True, exist_ok=True)
        MODEL_CACHE.write_text(json.dumps({"models": rows}), encoding="utf-8")
    except OSError:
        pass


def _load_cache() -> list[Model]:
    out = []
    for r in _read_json(MODEL_CACHE).get("models") or []:
        try:
            out.append(Model(r["value"], r["backend"], r["model_id"], r["label"], r["base_url"], int(r["ctx"]),
                             "", False, "", bool(r.get("remote"))))
        except (KeyError, TypeError, ValueError):
            pass
    return out


_cache: tuple[float, list[Model]] = (0.0, [] if os.environ.get("CDCLI_DEMO") else _load_cache())


def models(fresh: bool = False) -> list[Model]:
    """Every local and provider model (cached 20 s; the last list is kept on disk)."""
    global _cache
    if os.environ.get("CDCLI_DEMO"):
        return [Model("local:ollama:qwen3:8b", "ollama", "qwen3:8b", "qwen3:8b · Ollama", "http://127.0.0.1:11434",
                      32768, "ollama", True),
                Model("local:lmstudio:gemma-4-12b", "lmstudio", "gemma-4-12b", "Gemma 4 12B · LM Studio",
                      "http://127.0.0.1:1234", 32768, "lmstudio", False, "loads on first use")]
    if not fresh and time.time() - _cache[0] < 20:
        return _cache[1]
    found: list[Model] = []
    for fn in (_colibri, _lmstudio, _ollama, _custom):
        try:
            found += fn()
        except Exception:
            pass
    _cache = (time.time(), found)
    _save_cache(found)
    return found


def installed() -> bool:
    """Cheap check (no network): is any local runtime on this PC?"""
    return bool(os.environ.get("CDCLI_DEMO") or _cache[1] or COLI.is_file() or os.path.isfile(LMS)
                or shutil.which("ollama") or _cfg().get("local_endpoints"))


def get(value: str | None) -> Model | None:
    if not is_local(value):
        return None
    ms = models() if os.environ.get("CDCLI_DEMO") else _cache[1]   # never scan here: UI thread
    if value == VALUE:                                  # legacy "local:qwen4"
        return next((m for m in ms if m.backend == "colibri"), None) or \
            Model(VALUE, "colibri", "qwen4-35b-a3b-colibri", "qwen4-35b-a3b-colibri · colibri",
                  "http://127.0.0.1:8000", 65536, "colibri")
    if value.startswith("local:custom:"):               # from config, so the key is current and never cached
        parts = value.split(":", 3)
        e = _endpoint(parts[2]) if len(parts) == 4 else None
        if not e or not e.get("base_url"):
            return None
        hit = next((m for m in ms if m.value == value), None)
        base = e["base_url"].rstrip("/")
        return Model(value, f"custom:{parts[2]}", parts[3], f"{parts[3]} · {parts[2]}", base,
                     hit.ctx if hit else int(e.get("context") or 32768), endpoint_token(e) or "local",
                     True, "", is_remote(base))
    hit = next((m for m in ms if m.value == value), None)
    if hit:
        return hit
    parts = value.split(":", 2)                         # not found right now: rebuild from the value
    if len(parts) == 3:
        backend, mid = parts[1], parts[2]
        base = {"colibri": "http://127.0.0.1:8000", "ollama": "http://127.0.0.1:11434",
                "lmstudio": "http://127.0.0.1:1234"}.get(backend)
        if base:
            return Model(value, backend, mid, f"{mid} · {backend}", base, 65536 if backend == "colibri" else 32768,
                         backend)
    return None


def label(value: str | None) -> str:
    m = get(value)
    return (f"Provider · {m.label}" if m.remote else f"Local · {m.label}") if m else LABEL


def env(base: dict | None = None, value: str | None = VALUE) -> dict:
    m = get(value) or Model(VALUE, "colibri", "qwen4-35b-a3b-colibri", "", "http://127.0.0.1:8000", 65536, "colibri")
    e = dict(os.environ if base is None else base)
    e.update(ANTHROPIC_BASE_URL=m.base_url, ANTHROPIC_AUTH_TOKEN=m.token, ANTHROPIC_API_KEY="",
             ANTHROPIC_MODEL=m.model_id, ANTHROPIC_DEFAULT_OPUS_MODEL=m.model_id,
             ANTHROPIC_DEFAULT_SONNET_MODEL=m.model_id, ANTHROPIC_DEFAULT_HAIKU_MODEL=m.model_id,
             CLAUDE_CODE_SUBAGENT_MODEL=m.model_id, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
             API_TIMEOUT_MS="3000000", CLAUDE_CODE_MAX_OUTPUT_TOKENS="8192",
             CLAUDE_CODE_MAX_CONTEXT_TOKENS=str(m.ctx))
    return e


def cli_args(value: str | None = VALUE) -> list[str]:
    """Claude Code's own prompt is huge with every plugin/MCP/skill: keep the local one minimal."""
    m = get(value)
    return ["--bare", "--strict-mcp-config", "--disable-slash-commands",
            "--model", m.model_id if m else "qwen4-35b-a3b-colibri"]


CLI_ARGS = cli_args()   # back-compat


def budget(value: str | None) -> int:
    m = get(value)
    return max(4000, int(m.ctx * 0.4)) if m else BUDGET_TOKENS


# ------------------------------------------------------------------ servers
def ready(value: str | None = VALUE) -> bool:
    m = get(value)
    if not m:
        return False
    try:
        if m.backend == "colibri":
            j = _http_json(m.base_url + "/health")
            return j.get("loaded", True) is not False
        if m.backend == "ollama":
            _http_json(m.base_url + "/api/tags")
            return True
        if m.backend == "lmstudio":
            ids = {x["id"] for x in _http_json(m.base_url + "/v1/models").get("data") or []}
            return m.model_id in ids
        return True
    except Exception:
        return False


def start(value: str | None = VALUE, wait_s: int = 600) -> str | None:
    """Make the server (and model) ready. Returns an error message, or None when ready."""
    m = get(value)
    if not m:
        return f"model not found: {value}"
    if m.remote or ready(value):     # providers are always up; a bad key shows as the chat's error
        return None
    if m.backend == "colibri":
        if not COLI.is_file():
            return f"colibri not found at {COLI}"
        _run([sys.executable, str(COLI), "start", "--background", "--no-browser"], 120)
    elif m.backend == "lmstudio":
        _run([LMS, "server", "start"], 60)
        _run([LMS, "load", m.model_id, "--yes"], wait_s)
    elif m.backend == "ollama":
        exe = shutil.which("ollama")
        if not exe:
            return "Ollama is not running and `ollama` is not installed"
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)
    else:
        return f"{m.label} is not answering at {m.base_url}"
    t = time.time()
    while time.time() - t < wait_s:
        if ready(value):
            return None
        time.sleep(2)
    return f"{m.label} did not become ready"


def stop() -> str:
    return _run([sys.executable, str(COLI), "stop"], 120) if COLI.is_file() else ""


def _links() -> dict:
    try:
        return json.loads(LINKS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_link(new_id: str, origin: str, base: int, first: str) -> None:
    j = _links()
    j[new_id] = {"origin": origin, "base": base, "first": first}
    LINKS.parent.mkdir(parents=True, exist_ok=True)
    LINKS.write_text(json.dumps(j, indent=1), encoding="utf-8")


DROP_KEYS = ("requestRef", "requestId", "apiBlockIndex", "promptCacheRequested", "requestedModel",
             "advisorModel", "madeBy", "attributionSkill", "dataFlowOn", "thinkingDisplay",
             "thinkingDurationMs", "promptId", "turnPromptId", "turnOrigin", "turnPosition", "rowSource")


# ------------------------------------------------------------------ handoff
def find_transcript(session_id: str) -> Path | None:
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude")
    hits = list((root / "projects").glob(f"*/{session_id}.jsonl"))
    return max(hits, key=lambda p: p.stat().st_mtime) if hits else None


def _tokens(obj) -> int:
    return len(json.dumps(obj, ensure_ascii=False)) // 4


def _chain(rows: list[dict]) -> list[dict]:
    """The conversation as shown: walk parentUuid back from the newest main-chain entry."""
    by_id = {r["uuid"]: r for r in rows if r.get("uuid")}
    msgs = [r for r in rows if r.get("type") in KEEP_TYPES and not r.get("isSidechain")]
    if not msgs:
        return []
    if not msgs[-1].get("uuid"):           # hand-written / old transcripts: plain order
        return msgs
    out, cur, seen = [], msgs[-1], set()
    while cur and cur.get("uuid") not in seen:
        seen.add(cur["uuid"])
        out.append(cur)
        p = cur.get("parentUuid")          # stops at a /compact boundary, as Claude Code does
        cur = by_id.get(p) if p else None
    out.reverse()
    return [r for r in out if r.get("type") in KEEP_TYPES]


def _rows(path: Path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return rows


def _clean_content(content, target: str):
    if isinstance(content, str):
        return content
    out = []
    for b in content or []:
        t = b.get("type")
        if t in ("thinking", "redacted_thinking"):
            # real Claude signatures are long; local servers write none or a short tag
            if target == "local" or len(b.get("signature") or "") < 100:
                continue
        if target == "local" and t == "tool_result":
            b = dict(b)
            c = b.get("content")
            if isinstance(c, list):  # images and documents are too heavy for the local context
                c = "\n".join(x.get("text", "") if x.get("type") == "text" else f"[{x.get('type')} omitted]"
                              for x in c)
            if isinstance(c, str) and len(c) > TOOL_RESULT_CHARS:
                c = c[:TOOL_RESULT_CHARS] + f"\n[... {len(c) - TOOL_RESULT_CHARS} characters cut on handoff]"
            b["content"] = c
        if target == "local" and t in ("image", "document"):
            out.append({"type": "text", "text": f"[{t} omitted on handoff to the local model]"})
            continue
        out.append(b)
    return out


def _starts_turn(r: dict) -> bool:
    """A user message the model can start from: real text, not a tool result."""
    if r.get("type") != "user":
        return False
    c = (r.get("message") or {}).get("content")
    if isinstance(c, str):
        return True
    return not any(b.get("type") == "tool_result" for b in c or [])


def handoff(session_id: str, target: str, budget: int = BUDGET_TOKENS) -> tuple[str, dict]:
    """Copy a chat for `target` ("local" or "claude"). Returns (new session id, stats)."""
    if target not in ("local", "claude"):
        raise ValueError("target must be 'local' or 'claude'")
    src = find_transcript(session_id)
    if not src:
        raise FileNotFoundError(f"no transcript for session {session_id}")
    chain = _chain(_rows(src))
    link = _links().get(session_id)
    if target == "claude" and link and find_transcript(link["origin"]) and chain \
            and chain[0].get("uuid") == link.get("first"):   # not compacted on the local side
        # back to Claude: the full original chat, then only what was said on the local model
        chain = _chain(_rows(find_transcript(link["origin"]))) + chain[link["base"]:]
    cleaned = []
    for r in chain:
        r = {k: v for k, v in r.items() if k not in DROP_KEYS}
        m = dict(r.get("message") or {})
        m["content"] = _clean_content(m.get("content"), target)
        if not m["content"]:
            continue
        for k in ("container", "context_management", "diagnostics", "input_transformations", "stop_details"):
            m.pop(k, None)
        r["message"] = m
        cleaned.append(r)
    dropped = 0
    if target == "local":
        total, start_i = 0, len(cleaned)
        for i in range(len(cleaned) - 1, -1, -1):
            total += _tokens(cleaned[i]["message"])
            if total > budget:
                break
            if _starts_turn(cleaned[i]):
                start_i = i
        if start_i == len(cleaned):  # even the newest turn is over budget: keep from its start anyway
            start_i = next((i for i in range(len(cleaned) - 1, -1, -1) if _starts_turn(cleaned[i])), 0)
        dropped = start_i
        cleaned = cleaned[start_i:]
    new_id = str(uuid.uuid4())
    if dropped and cleaned:
        note = (f"[Handoff note: {dropped} earlier messages of this chat were left out to fit the local "
                f"model's context. The full chat is session {session_id}.]")
        m = cleaned[0]["message"]
        c = m.get("content")
        m["content"] = note + "\n\n" + c if isinstance(c, str) else [{"type": "text", "text": note}] + list(c)
    out, parent = [], None
    for r in cleaned:
        r = dict(r, sessionId=new_id, parentUuid=parent, uuid=str(uuid.uuid4()))
        r.pop("logicalParentUuid", None)
        out.append(r)
        parent = r["uuid"]
    if out and out[-1].get("type") == "assistant":
        lp = {"type": "last-prompt", "leafUuid": out[-1]["uuid"], "sessionId": new_id}
    else:
        lp = None
    dst = src.with_name(new_id + ".jsonl")
    with open(dst, "w", encoding="utf-8") as f:
        for r in out + ([lp] if lp else []):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    if target == "local":
        _save_link(new_id, session_id, len(out), out[0]["uuid"] if out else "")
    return new_id, {"kept": len(out), "dropped": dropped, "tokens": sum(_tokens(r["message"]) for r in out),
                    "path": str(dst)}


def main(argv: list[str]) -> int:
    if argv[:1] == ["handoff"] and len(argv) == 3:
        new_id, st = handoff(argv[1], argv[2])
        print(new_id)
        print(json.dumps(st), file=sys.stderr)
        return 0
    if argv[:1] == ["list"]:
        for m in models(fresh=True):
            print(f"{'on ' if m.running else 'off'}  {m.value}  ctx={m.ctx}  {m.note}")
        return 0
    if argv[:1] == ["status"]:
        print("ready" if ready(argv[1] if len(argv) > 1 else VALUE) else "not running")
        return 0
    if argv[:1] == ["start"]:
        err = start(argv[1] if len(argv) > 1 else VALUE)
        print(err or "ready")
        return 1 if err else 0
    if argv[:1] == ["stop"]:
        print(stop())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
