# Always-on skills (every session, every chat)

The user does not need to name these skills. Run them in every session.

Before your first reply in a session, load all five with the Skill tool, one call each:
1. `caveman-token-optimizer`: terse replies with full technical accuracy.
2. `ponytail`: the simplest, shortest solution that works.
3. `antislop`: rules for UI, web pages, user-facing copy and code comments.
4. `stop-slop`: remove AI writing patterns from prose.
5. `humanizer`: make text read like a person wrote it.

Apply them all for the rest of the session. They also apply in sub-agents you start: tell each one to load them.
If two conflict, the user's explicit request wins, then caveman (brevity), then ponytail.
Code, commands, paths and error text are always exact. Only prose is compressed or reworded.

# Tools you may use whenever useful (no need to ask)

- **rtk** (source `~/rtk`): token-saving command proxy. A PreToolUse hook already rewrites Bash commands. Run `rtk gain` to see the savings.
- **ECC** (plugin `ecc@ecc`, source `~/ECC`): agents, skills, commands and hooks for TDD, review, security and planning.
- **watermarks-remover** (plugin, source `~/watermarks-remover`): `remove-ai-marks` and `clean-user-facing-text` skills. They strip AI tells and hidden characters from user-facing text.
- **lightpanda** (skill `lightpanda-browser`, source `~/lightpanda-browser`): a fast headless browser with a CDP server on `localhost:9222`. It has no native Windows build, so run it in WSL (`Ubuntu-24.04`) and connect from Windows.
- **sculta** (MCP `sculta`, CLI `sculta`): 3D modeling.
