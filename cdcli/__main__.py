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
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(src, work)
        os.environ.update(CDCLI_DEMO="1", CLAUDE_CONFIG_DIR=str(work / "claude"), CDCLI_HOME=str(work / "app"))
        args.no_probe = True
    if not shutil.which("claude") and not args.demo:
        print("Note: the `claude` CLI was not found on PATH. Install Claude Code to chat "
              "(https://code.claude.com/docs). Browsing still works; try --demo for a tour.", file=sys.stderr)
    from .app import DesktopApp
    DesktopApp(use_probe=not args.no_probe).run()


if __name__ == "__main__":
    sys.exit(main())
