# Always-on skills (every session, every chat)

The user does not need to name these skills. Run them in every session.

Before your first reply in a session, load all five with the Skill tool, one call each:
1. `caveman-token-optimizer`: terse replies with full technical accuracy.
2. `ponytail`: the simplest, shortest solution that works.
3. `antislop`: rules for UI, web pages, user-facing copy and code comments.
4. `stop-slop`: remove AI writing patterns from prose.
5. `humanizer`: make text read like a person wrote it.

Apply them all for the rest of the session.
If two conflict, the user's explicit request wins, then caveman (brevity), then ponytail.
Code, commands, paths and error text are always exact. Only prose is compressed or reworded.

# Tools you may use whenever useful (no need to ask)

- **rtk** (source `~/rtk`): token-saving command proxy. A PreToolUse hook already rewrites Bash commands. Run `rtk gain` to see the savings.
  Known quirk: when rtk runs a Git Bash tool (grep, sed, cat), an argument written `@name` that matches an existing file is replaced by that file's contents. Use the Grep tool, or write the pattern as `[@]name`.
- **ECC** (plugin `ecc@ecc`, source `~/ECC`): agents, skills, commands and hooks for TDD, review, security and planning.
- **watermarks-remover** (plugin, source `~/watermarks-remover`): `remove-ai-marks` and `clean-user-facing-text` skills. They strip AI tells and hidden characters from user-facing text.
- **lightpanda** (skill `lightpanda-browser`, source `~/lightpanda-browser`): a fast headless browser with a CDP server on `localhost:9222`. It has no native Windows build. It is installed in WSL at `~/.local/bin/lightpanda`. Start it with `wsl -d <your-distro> -- bash -lc 'setsid nohup ~/.local/bin/lightpanda serve --host 0.0.0.0 --port 9222 >/tmp/lp.log 2>&1 </dev/null &'`, then connect Playwright or Puppeteer from Windows to `http://127.0.0.1:9222`. Stop it with `wsl -d <your-distro> -- bash -lc 'kill $(pgrep -x lightpanda)'`.
- **sculta** (MCP `sculta`, CLI `sculta`): 3D modeling.
