"""Local model backend (colibri serving the abliterated Qwen4-35B-A3B) and chat handoff.

A chat moves between Claude and the local model as a *copy*: `handoff()` writes a new
transcript next to the original, cleaned for the target, and returns its session id.
The original transcript is never modified, so you can always go back to it.

  to local:  drop thinking blocks and bookkeeping records, shorten huge tool results,
             keep only the newest turns that fit the local context window.
  to claude: drop the local model's thinking blocks (their "colibri-local" signature
             would be rejected by the Anthropic API) and bookkeeping records.

CLI:  python -m cdcli.local_model handoff <session-id> local|claude
      python -m cdcli.local_model status | start | stop
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

HOME = Path.home()
COLI = HOME / "colibri" / "c" / "coli"
BASE_URL = "http://127.0.0.1:8000"
MODEL_ID = "qwen4-35b-a3b-colibri"
VALUE = "local:qwen4"                       # the dashboard's model-picker value
LABEL = "Local · Qwen4 35B abliterated"
DESC = "colibri on this PC: private, offline, slower"
CTX_TOKENS = 65536
BUDGET_TOKENS = 24000                       # history kept on handoff; leaves room for prompt + answer
TOOL_RESULT_CHARS = 4000
# Claude Code's own prompt is huge with every plugin/MCP/skill: keep the local one minimal.
CLI_ARGS = ["--bare", "--strict-mcp-config", "--disable-slash-commands",
            "--model", MODEL_ID]
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
KEEP_TYPES = ("user", "assistant")
LINKS = HOME / ".claude-desktop-cli" / "handoffs.json"   # local copy id -> {origin, base}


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


def is_local(model: str | None) -> bool:
    return bool(model) and model.startswith("local:")


def env(base: dict | None = None) -> dict:
    e = dict(os.environ if base is None else base)
    e.update(ANTHROPIC_BASE_URL=BASE_URL, ANTHROPIC_AUTH_TOKEN="colibri", ANTHROPIC_API_KEY="",
             ANTHROPIC_MODEL=MODEL_ID, ANTHROPIC_DEFAULT_OPUS_MODEL=MODEL_ID,
             ANTHROPIC_DEFAULT_SONNET_MODEL=MODEL_ID, ANTHROPIC_DEFAULT_HAIKU_MODEL=MODEL_ID,
             CLAUDE_CODE_SUBAGENT_MODEL=MODEL_ID, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
             API_TIMEOUT_MS="3000000", CLAUDE_CODE_MAX_OUTPUT_TOKENS="8192",
             CLAUDE_CODE_MAX_CONTEXT_TOKENS=str(CTX_TOKENS))
    return e


# ------------------------------------------------------------------ server
def installed() -> bool:
    return COLI.is_file()


def ready() -> bool:
    try:
        with urllib.request.urlopen(BASE_URL + "/health", timeout=2) as r:
            body = r.read().decode("utf-8", "replace")
        j = json.loads(body) if body.strip().startswith("{") else {}
        return r.status == 200 and j.get("loaded", True) is not False
    except Exception:
        return False


def _coli(*args: str, timeout: int = 120) -> str:
    r = subprocess.run([sys.executable, str(COLI), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout, creationflags=NOWIN)
    return (r.stdout + r.stderr).strip()


def start(wait_s: int = 600) -> str | None:
    """Start colibri if it is not answering. Returns an error message, or None when ready."""
    if ready():
        return None
    if not installed():
        return f"colibri not found at {COLI}"
    _coli("start", "--background", "--no-browser")
    t = time.time()
    while time.time() - t < wait_s:
        if ready():
            return None
        time.sleep(2)
    return "colibri did not become ready (see `coli logs -n 50`)"


def stop() -> str:
    return _coli("stop")


# ------------------------------------------------------------------ handoff
def find_transcript(session_id: str) -> Path | None:
    hits = list((HOME / ".claude" / "projects").glob(f"*/{session_id}.jsonl"))
    return max(hits, key=lambda p: p.stat().st_mtime) if hits else None


def _tokens(obj) -> int:
    return len(json.dumps(obj, ensure_ascii=False)) // 4


def _chain(rows: list[dict]) -> list[dict]:
    """The conversation as shown: walk parentUuid back from the newest main-chain entry."""
    by_id = {r["uuid"]: r for r in rows if r.get("uuid")}
    msgs = [r for r in rows if r.get("type") in KEEP_TYPES and not r.get("isSidechain")]
    if not msgs:
        return []
    out, cur, seen = [], msgs[-1], set()
    while cur and cur["uuid"] not in seen:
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
            if target == "local" or b.get("signature") == "colibri-local":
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
    if argv[:1] == ["status"]:
        print("ready" if ready() else "not running")
        return 0
    if argv[:1] == ["start"]:
        err = start()
        print(err or "ready")
        return 1 if err else 0
    if argv[:1] == ["stop"]:
        print(stop())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
