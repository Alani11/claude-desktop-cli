import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path


def main() -> None:
    from . import __version__
    ap = argparse.ArgumentParser(
        prog="claude-desktop-cli",
        description="The Claude desktop app's Code tab in your terminal: chats, settings, skills, "
                    "connectors, context and plan usage.")
    ap.add_argument("--no-probe", action="store_true",
                    help="don't start the read-only claude CLI probe (context breakdown and connectors become unavailable)")
    ap.add_argument("--demo", action="store_true",
                    help="run on built-in sample data (no login needed, nothing of yours is read or written)")
    ap.add_argument("--version", action="version", version=f"claude-desktop-cli {__version__}")
    args = ap.parse_args()
    os.environ.setdefault("COLORTERM", "truecolor")
    if args.demo:
        src = Path(__file__).parent / "demo"
        work = Path(tempfile.gettempdir()) / "claude-desktop-cli-demo"
        if not (os.environ.get("CDCLI_DEMO_KEEP") and work.is_dir()):    # a Restart keeps demo settings
            shutil.rmtree(work, ignore_errors=True)
            shutil.copytree(src, work)
        os.environ.update(CDCLI_DEMO="1", CLAUDE_CONFIG_DIR=str(work / "claude"), CDCLI_HOME=str(work / "app"))
        args.no_probe = True
    if not shutil.which("claude") and not args.demo:
        print("Note: the `claude` CLI was not found on PATH. Install Claude Code to chat "
              "(https://code.claude.com/docs). Browsing still works; try --demo for a tour.", file=sys.stderr)
    if not args.demo and not os.environ.get("CLAUDE_CONFIG_DIR"):
        _use_profile()
    from . import fmt
    try:
        import json
        home = Path(os.environ.get("CDCLI_HOME") or Path.home() / ".claude-desktop-cli")
        cfg = json.loads((home / "config.json").read_text(encoding="utf-8"))
    except Exception:
        cfg = {}
    table = fmt.apply_theme(cfg.get("theme") or "dark",
                            cfg.get("code_theme") or ("friendly" if cfg.get("theme") == "light" else None))
    from .app import DesktopApp
    if table:
        DesktopApp.CSS = fmt.themed_css((Path(__file__).parent / "app.tcss").read_text(encoding="utf-8"), table)
        DesktopApp.CSS_PATH = None
    app = DesktopApp(use_probe=not args.no_probe)
    if cfg.get("theme") == "light":
        app.theme = "textual-light"      # Textual's own widgets (selects, switches) follow
    if app.run() == "restart":    # switched account profile
        import subprocess
        env = dict(os.environ, CDCLI_DEMO_KEEP="1") if args.demo else dict(os.environ)
        if env.pop("CDCLI_PROFILE_SET", None):          # we set it: let the new run pick the new profile
            env.pop("CLAUDE_CONFIG_DIR", None)
        return subprocess.call([sys.executable, "-m", "cdcli", *sys.argv[1:]], env=env)


def _use_profile() -> None:
    """Run as the account profile picked in Settings › Account (its own CLAUDE_CONFIG_DIR)."""
    import json
    home = Path(os.environ.get("CDCLI_HOME") or Path.home() / ".claude-desktop-cli")
    try:
        name = json.loads((home / "config.json").read_text(encoding="utf-8")).get("profile") or "default"
    except Exception:
        return
    d = home / "profiles" / name
    if name != "default" and d.is_dir():
        os.environ.update(CLAUDE_CONFIG_DIR=str(d), CDCLI_PROFILE_SET="1")


if __name__ == "__main__":
    sys.exit(main())
