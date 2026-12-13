"""Talk to Claude Code over its SDK stream-json protocol.

`ClaudeProc` runs `claude -p --input-format stream-json --output-format stream-json`
and handles control requests/responses. Two flavours:

* `Probe`  - read-only (--no-session-persistence, hooks disabled). Only control
             requests such as `get_context_usage` / `mcp_status` are sent, so no
             tokens are spent and the transcript is never written.
* `chat.ChatSession` - a real, persisted conversation (see chat.py).
"""
from __future__ import annotations

import asyncio
import itertools
import json
import os
import shutil
import subprocess
import time
from typing import Callable

PERM_FLAG = {"default": "manual"}   # desktop store name -> CLI --permission-mode value


class ClaudeProc:
    extra_args: list[str] = []      # e.g. ["--mcp-config", path] set by the app
    append_prompt: str | None = None  # e.g. the branch-prefix rule from Settings

    def __init__(self, cwd: str, on_event: Callable[[dict], None] | None = None):
        self.cwd = cwd if cwd and os.path.isdir(cwd) else os.path.expanduser("~")
        self.on_event = on_event
        self.proc: asyncio.subprocess.Process | None = None
        self.started_at = 0.0
        self._pending: dict[str, asyncio.Future] = {}
        self._ids = itertools.count(1)
        self._reader: asyncio.Task | None = None
        self.error: str | None = None
        self.init_info: dict = {}

    def build_args(self, exe: str) -> list[str]:
        raise NotImplementedError

    def child_env(self, env: dict) -> dict:
        return env

    def launch_extra(self) -> list[str]:
        return list(ClaudeProc.extra_args)

    async def start(self) -> None:
        exe = shutil.which("claude")
        if not exe:
            self.error = "claude CLI not found on PATH"
            return
        env = dict(os.environ)
        # Use the claude.ai login like the desktop app does (an API key would hide connectors).
        for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
            env.pop(k, None)
        env = self.child_env(env)
        try:
            self.proc = await asyncio.create_subprocess_exec(
                *self.build_args(exe), *self.launch_extra(), cwd=self.cwd, env=env,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, limit=64 * 1024 * 1024,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            self.error = f"could not start claude CLI ({type(e).__name__})"
            return
        self.started_at = time.time()
        self._reader = asyncio.create_task(self._read())
        try:
            self.init_info = await self.request("initialize", timeout=90)
        except Exception as e:
            self.error = f"claude CLI did not initialize ({type(e).__name__})"

    async def _read(self) -> None:
        assert self.proc and self.proc.stdout
        while True:
            try:
                line = await self.proc.stdout.readline()
            except Exception:
                break
            if not line:
                break
            try:
                j = json.loads(line)
            except Exception:
                continue
            if j.get("type") == "control_response":
                resp = j.get("response") or {}
                fut = self._pending.pop(resp.get("request_id"), None)
                if fut and not fut.done():
                    if resp.get("subtype") == "success":
                        fut.set_result(resp.get("response") or {})
                    else:
                        fut.set_exception(RuntimeError(str(resp.get("error", "error"))[:200]))
                continue
            if self.on_event:
                try:
                    self.on_event(j)
                except Exception:
                    pass
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(RuntimeError("claude CLI exited"))
        self._pending.clear()
        if not self.error:
            self.error = "claude CLI exited"
        if self.on_event:
            try:
                self.on_event({"type": "_exited"})
            except Exception:
                pass

    async def write(self, obj: dict) -> None:
        if not self.proc or not self.proc.stdin or self.proc.returncode is not None:
            raise RuntimeError(self.error or "claude CLI not running")
        self.proc.stdin.write((json.dumps(obj) + "\n").encode())
        await self.proc.stdin.drain()

    async def request(self, subtype: str, timeout: float = 30, **extra) -> dict:
        rid = f"cdcli-{next(self._ids)}"
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        try:
            await self.write({"type": "control_request", "request_id": rid, "request": {"subtype": subtype, **extra}})
        except Exception:
            self._pending.pop(rid, None)
            raise
        return await asyncio.wait_for(fut, timeout)

    async def respond(self, request_id: str, response: dict) -> None:
        await self.write({"type": "control_response",
                          "response": {"subtype": "success", "request_id": request_id, "response": response}})

    @property
    def alive(self) -> bool:
        return bool(self.proc and self.proc.returncode is None)

    def stop(self) -> None:
        p = self.proc
        self.proc = None
        if not p or p.returncode is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                p.kill()
        except Exception:
            pass
        if self._reader:
            self._reader.cancel()


class Probe(ClaudeProc):
    """Read-only: resumes the session without persisting anything and without hooks."""

    def __init__(self, session_id: str, cwd: str, model: str | None):
        super().__init__(cwd)
        self.session_id = session_id
        self.model = model

    def build_args(self, exe: str) -> list[str]:
        args = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
                "--verbose", "--resume", self.session_id, "--no-session-persistence",
                "--settings", '{"disableAllHooks":true}']
        if self.model:
            args += ["--model", self.model]
        return args
