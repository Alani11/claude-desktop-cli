"""Core logic checks. Run: python tests/test_core.py  (or pytest)."""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ["CLAUDE_CONFIG_DIR"] = str(TMP / "claude")
os.environ["CDCLI_HOME"] = str(TMP / "app")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cdcli import catalog, config  # noqa: E402


def test_slash_token():
    t = catalog.slash_token
    assert t("/cav", 4) == (0, "/cav")
    assert t("/caveman /pon", 13) == (9, "/pon")          # second skill
    assert t("hi /x", 5) == (3, "/x")
    assert t("a/b", 3) is None                          # not after whitespace
    assert t("see /usr/bin", 12) is None                # a path
    assert t("/caveman done", 13) is None               # cursor past the token


def test_settings_roundtrip_keeps_other_keys():
    p = config.USER_SETTINGS
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"hooks": {"Stop": [1]}, "model": "opus"}))
    config.set_setting("permissions.defaultMode", "plan")
    config.set_setting("model", None)
    d = json.loads(p.read_text())
    assert d == {"hooks": {"Stop": [1]}, "permissions": {"defaultMode": "plan"}}
    assert json.loads(Path(str(p) + ".cdcli-backup").read_text())["model"] == "opus"


def test_broken_json_never_overwritten():
    p = config.USER_SETTINGS
    p.write_text("{ broken")
    try:
        config.set_setting("model", "opus")
        raise AssertionError("should refuse")
    except config.ConfigError:
        pass
    assert p.read_text() == "{ broken"
    try:
        config.write_json_text(p, "[1]")
        raise AssertionError("should refuse non-object")
    except config.ConfigError:
        pass


def test_skill_scan_finds_user_and_plugin_skills():
    sk = config.CLAUDE_DIR / "skills" / "demo"
    sk.mkdir(parents=True, exist_ok=True)
    (sk / "SKILL.md").write_text("---\nname: demo\ndescription: >\n  multi line\n  desc\n---\n")
    catalog._cache.clear()
    hit = next(c for c in catalog.scan() if c["name"] == "demo")
    assert hit["description"] == "multi line desc" and hit["kind"] == "skill"


def test_quiet_hours_wrap_midnight():
    assert config.quiet_now("22-07", 23) and config.quiet_now("22-07", 3)
    assert not config.quiet_now("22-07", 12) and not config.quiet_now("", 3) and config.quiet_now("13-14", 13)


def test_jsonc_keeps_urls_and_drops_comments():
    p = config.APP_DIR / "c.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('{// note\n "u": "http://a//b", /* x */ "l": [1, 2,],}', encoding="utf-8")
    assert config.read_jsonc(p) == {"u": "http://a//b", "l": [1, 2]}


def test_your_claude_goes_into_prompt():
    config.set_app("you_name", "Ada")
    config.set_app("branch_prefix", "")
    assert config.branch_prompt() == "The user would like to be called Ada."


def test_lmstudio_lists_only_chat_models():
    from cdcli import local_model
    ms = local_model.lmstudio_models([{"type": "embedding", "modelKey": "nomic"},
                                      {"type": "llm", "modelKey": "qwen3-8b", "displayName": "Qwen3 8B",
                                       "maxContextLength": 40960}], 1337, {"qwen3-8b"})
    assert [m.value for m in ms] == ["local:lmstudio:qwen3-8b"]
    assert ms[0].base_url == "http://127.0.0.1:1337" and ms[0].ctx == 40960 and ms[0].running


def test_always_on_toggle_keeps_bytes():
    md = config.USER_MEMORY
    md.parent.mkdir(parents=True, exist_ok=True)
    before = "# mine\r\ncafé ✓".encode("utf-8")                 # CRLF, non-ASCII, no final newline
    md.write_bytes(before)
    assert not config.always_on_enabled()
    config.set_always_on(True)
    config.set_always_on(True)                                  # twice: still one line
    assert md.read_bytes() == before + b"\r\n@ALWAYS-ON.md\r\n"
    assert config.always_on_enabled() and config.ALWAYS_ON.exists()   # list copied from the template
    assert config.always_on_skills()[:2] == ["caveman-token-optimizer", "ponytail"]
    config.set_always_on(False)
    assert md.read_bytes() == before + b"\r\n" and not config.always_on_enabled()


def test_mods_reach_every_model_but_skills_skip_claude():
    config.set_always_on(True)
    config.new_mod("french")
    (config.MODS_DIR / "french.md").write_text("Reply in French.", encoding="utf-8")
    local, claude = config.mods_prompt(claude=False), config.mods_prompt(claude=True)
    assert "[ponytail]" in local and "[french] Reply in French." in local and config.SKILL_TAG not in local
    assert "[ponytail]" not in claude and "[french]" in claude          # full skills load on Claude instead
    config.set_mod("ponytail", False)
    assert "[ponytail]" not in config.mods_prompt(claude=False)
    config.set_always_on(False)


def test_provider_lists_models_and_resolves_after_restart():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from cdcli import local_model
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, obj):
            b = json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            seen.append(self.headers.get("authorization"))
            self._send({"data": [{"id": "big-1", "context_window_tokens": 131072}, {"id": "small:free"},
                                 {"id": "text-embed-3", "supports_embeddings": True}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append(body["model"])
            self._send({"type": "message", "content": [{"type": "text", "text": "h"}]})

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    try:
        assert local_model.remote_models(url, "k") == [("big-1", 131072), ("small:free", 0)]
        assert local_model.check_provider(url, "k", "big-1") is None and seen[-1] == "big-1"
        local_model.save_key("Fake", "sk-test-123")
        assert "sk-test-123" not in local_model.KEYS.read_text()                       # encrypted at rest on Windows
        config.set_app("local_endpoints", [{"name": "Fake", "base_url": url}])
        ms = local_model.models(fresh=True)
        assert {m.value for m in ms} >= {"local:custom:Fake:big-1", "local:custom:Fake:small:free"}
        assert seen[-1] == "Bearer sk-test-123"
        assert "sk-test-123" not in local_model.MODEL_CACHE.read_text()                 # key never cached
        local_model._cache = (0.0, local_model._load_cache())                          # like a restart
        m = local_model.get("local:custom:Fake:small:free")
        assert m and m.base_url == url and m.model_id == "small:free" and m.token == "sk-test-123"
        assert local_model.env({}, m.value)["ANTHROPIC_BASE_URL"] == url
        # a model id added by hand shows even though the provider doesn't list it; listed ones aren't doubled
        config.set_app("local_endpoints", [{"name": "Fake", "base_url": url,
                                            "extra_models": ["hidden-1:free", "big-1"]}])
        vals = [m.value for m in local_model.models(fresh=True) if m.backend == "custom:Fake"]
        assert vals.count("local:custom:Fake:big-1") == 1 and "local:custom:Fake:hidden-1:free" in vals
        assert local_model.get("local:custom:Fake:hidden-1:free").model_id == "hidden-1:free"
    finally:
        srv.shutdown()
        config.set_app("local_endpoints", [])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
