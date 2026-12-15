# Always-on skills

Loads a fixed set of skills in every Claude Code session, so you don't have to type them at the start of each chat. It works in the CLI, the desktop app and this dashboard, because they all read the same `~/.claude/CLAUDE.md`.

The skills are `caveman-token-optimizer`, `ponytail`, `antislop`, `stop-slop` and `humanizer`. The file also lists tools Claude can use without being asked: rtk, ECC, watermarks-remover and lightpanda.

## Install

In the dashboard: Settings → Your setup → **Always-on skills**. The switch adds or removes the import line, and **Always-on list → Edit** opens the file.

Without the dashboard:

```powershell
powershell -ExecutionPolicy Bypass -File extras/always-on-skills/install.ps1
```

This copies `ALWAYS-ON.md` into your config dir (`CLAUDE_CONFIG_DIR`, or `~/.claude` if that isn't set). It adds the line `@ALWAYS-ON.md` to `CLAUDE.md` and saves a backup first. It warns you about any skill that isn't installed.

For a dashboard profile, set `CLAUDE_CONFIG_DIR` to that profile's folder before you run it.

## Change the list

Edit `ALWAYS-ON.md` in your config dir. To turn it off, delete the `@ALWAYS-ON.md` line from `CLAUDE.md`.

## Cost

Each session loads every skill on the list before its first reply. The five skills add up to about 107 KB. In one test with this setup and the ECC plugin installed, a one-line "say hi" prompt took 10 turns and cost $0.78. Drop the skills you don't need.

For lightpanda, replace `<your-distro>` in `ALWAYS-ON.md` with your WSL distro name (see `wsl -l`).
