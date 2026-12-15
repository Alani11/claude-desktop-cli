"""A real, interactive Claude Code conversation driven over stream-json.

The process is the same engine the desktop app's Code tab runs: messages are
persisted to ~/.claude/projects/<project>/<session>.jsonl, hooks run, MCP
servers load, and permission prompts are routed back to us
(--permission-prompt-tool stdio) so the UI can ask the user.
"""
from __future__ import annotations

import os
from typing import Callable

from . import config, local_model
from .probe import PERM_FLAG, ClaudeProc
from .transcript import Item


class ChatSession(ClaudeProc):
    def __init__(self, sid: str, cli_session_id: str, cwd: str, *, resume: bool,
                 model: str | None, effort: str | None, permission_mode: str | None,
                 on_update: Callable[["ChatSession", dict], None]):
        super().__init__(cwd, on_event=self._handle)
        self.sid = sid                          # dashboard session id
        self.cli_session_id = cli_session_id
        self.resume = resume
        self.model = model
        self.effort = effort
        self.permission_mode = permission_mode
        self.on_update = on_update
        # live turn state
        self.running = False
        self.live: list[Item] = []              # items produced since the last disk reload
        self.stream_text = ""                   # assistant text streaming in right now
        self.thinking = False
        self.perms: list[dict] = []             # pending can_use_tool requests
        self.last_error: str | None = None
        self.turn_cost: float | None = None

    def build_args(self, exe: str) -> list[str]:
        args = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
                "--verbose", "--include-partial-messages", "--permission-prompt-tool", "stdio"]
        args += ["--resume", self.cli_session_id] if self.resume else ["--session-id", self.cli_session_id]
        if self.local:
            args += local_model.cli_args(self.model)
        elif self.model and self.model != "default":
            args += ["--model", self.model]
        if self.effort and not self.local:
            args += ["--effort", self.effort]
        if self.permission_mode:
            args += ["--permission-mode", PERM_FLAG.get(self.permission_mode, self.permission_mode)]
        ap = config.chat_prompt(claude=not self.local)     # Your Claude, instructions and mods, every model
        if ap:
            # a file, not an argument: the npm .cmd shim cuts arguments at newlines
            f = config.APP_DIR / "prompts" / f"{self.cli_session_id}.md"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(ap, encoding="utf-8")
            args += ["--append-system-prompt-file", str(f)]
        return args

    @property
    def local(self) -> bool:
        return local_model.is_local(self.model)

    def child_env(self, env: dict) -> dict:
        return local_model.env(env, self.model) if self.local else env

    def launch_extra(self) -> list[str]:
        return [] if self.local else list(ClaudeProc.extra_args)   # no desktop MCP config on the local model

    # ------------------------------------------------------------ outgoing
    async def send(self, text: str, attachments: list[dict] | None = None, shown: str | None = None) -> None:
        names = [a["name"] for a in attachments or []]
        shown = (shown if shown is not None else text) + ("\n" + "  ".join("📎 " + n for n in names) if names else "")
        self.live.append(Item("user", text=shown))
        self.running, self.last_error, self.turn_cost = True, None, None
        self.on_update(self, {"type": "_sent"})
        content: str | list = text
        if attachments:
            content = [a["block"] for a in attachments] + ([{"type": "text", "text": text}] if text else [])
        await self.write({"type": "user", "message": {"role": "user", "content": content},
                          "parent_tool_use_id": None, "session_id": self.cli_session_id})

    async def answer(self, perm: dict, response: dict) -> None:
        if perm in self.perms:
            self.perms.remove(perm)
        await self.respond(perm["request_id"], response)
        self.on_update(self, {"type": "_perm_answered"})

    async def interrupt(self) -> None:
        for p in list(self.perms):  # a pending prompt would block the interrupt
            await self.answer(p, {"behavior": "deny", "message": "User interrupted", "interrupt": True})
        await self.request("interrupt", timeout=15)

    # ------------------------------------------------------------ incoming
    def _flush_stream(self) -> None:
        if self.stream_text.strip():
            self.live.append(Item("assistant", text=self.stream_text.strip()))
        self.stream_text = ""

    def _handle(self, j: dict) -> None:
        t = j.get("type")
        if t == "stream_event":
            ev = j.get("event") or {}
            if j.get("parent_tool_use_id"):
                return
            et = ev.get("type")
            if et == "content_block_start":
                bt = (ev.get("content_block") or {}).get("type")
                self.thinking = bt in ("thinking", "redacted_thinking")
            elif et == "content_block_delta":
                d = ev.get("delta") or {}
                if d.get("type") == "text_delta":
                    self.thinking = False
                    self.stream_text += d.get("text", "")
                    self.on_update(self, {"type": "_delta"})
                return
            elif et == "content_block_stop":
                self.thinking = False
            self.on_update(self, j)
            return
        if t == "assistant":
            if j.get("parent_tool_use_id"):
                return
            for b in (j.get("message") or {}).get("content") or []:
                bt = b.get("type")
                if bt == "text":
                    self.stream_text = ""          # the full block replaces the streamed copy
                    if b.get("text", "").strip():
                        self.live.append(Item("assistant", text=b["text"].strip()))
                elif bt == "tool_use":
                    self._flush_stream()
                    tool = {"name": b.get("name", ""), "input": b.get("input") or {}, "id": b.get("id")}
                    if self.live and self.live[-1].kind == "tools":
                        self.live[-1].tools.append(tool)
                    else:
                        self.live.append(Item("tools", tools=[tool]))
        elif t == "control_request":
            req = j.get("request") or {}
            if req.get("subtype") == "can_use_tool":
                self.perms.append({"request_id": j.get("request_id"), **req})
            else:  # unknown host callback: answer so the CLI never hangs
                import asyncio
                asyncio.ensure_future(self.write({"type": "control_response", "response": {
                    "subtype": "error", "request_id": j.get("request_id"),
                    "error": f"unsupported by terminal client: {req.get('subtype')}"}}))
        elif t == "result":
            self._flush_stream()
            self.running, self.thinking = False, False
            self.perms.clear()
            self.turn_cost = j.get("total_cost_usd")
            if j.get("is_error") or (j.get("subtype") or "success") != "success":
                errs = j.get("errors") or []
                self.last_error = (j.get("result") or "; ".join(map(str, errs)) or j.get("subtype") or "error")[:400]
        elif t == "system" and j.get("subtype") == "init":
            self.resume = True   # from now on restarts must resume this session
        elif t == "_exited":
            if self.running:
                self.last_error = self.error or "claude CLI exited"
            self._flush_stream()
            self.running, self.thinking = False, False
            self.perms.clear()
        self.on_update(self, j)


def cwd_ok(cwd: str) -> bool:
    return bool(cwd) and os.path.isdir(cwd)
