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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
