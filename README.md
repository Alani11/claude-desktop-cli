<div align="center">

# claude-desktop-cli

**The Claude desktop app's Code tab, in your terminal.**
Chats, Settings, every skill, connectors, live context and plan usage, in one keyboard-driven window.

![main view](docs/main.png)

`pipx install git+https://github.com/Alani11/claude-desktop-cli` · `claude-desktop-cli --demo`

</div>

> Unofficial community project, not made or endorsed by Anthropic. It drives the official
> [`claude` CLI](https://code.claude.com/docs) that you already have installed and signed in to.

---

## Why

Claude Code's CLI is powerful but shows one chat at a time. The desktop app has the sidebar,
settings, context meter and usage limits, but needs a desktop. This gives you **both in any terminal**:
over SSH, on a second monitor, or in a tiling window manager.

## Features

| | |
|---|---|
| **All your chats** | Desktop-app chats *and* plain `claude` CLI chats in one sidebar, grouped by project. Status labels show **working**, **needs you** and **ready ✓**. |
| **Real chat** | Streams replies and asks before tools run (Allow / Always / Deny). Answers Claude's questions, attaches files and images, accepts long pastes. Stop with Esc. |
| **Every skill, every time** | Type `/` **anywhere** in the message: start, middle or a new line, for the 2nd and 10th skill too. Skills are read from disk, so the list works before Claude starts. |
| **Settings like the desktop app** | Personal instructions, auto memory, output style, `settings.json`, default model, thinking, advisor, permission mode, language, branch prefix, transcript view and more. Each control writes the real file. |
| **Built-in editor** | Edit `CLAUDE.md`, project instructions and `settings.json` in place. JSON is validated before saving, and a backup is always kept. |
| **Live context meter** | The same per-category breakdown as `/context`: messages, tools, skills, memory, agents and free space. |
| **Plan usage** | Session and weekly limits with exact reset times, and a per-surface breakdown. |
| **Connectors** | Every MCP server and claude.ai connector, with reconnect, sign-in and on/off. Desktop-only MCP servers and extensions also load in terminal chats. |
| **Changes & preview** | `git diff` of the workspace, files edited in this chat, and local URLs Claude started. Click to open. |
| **Transcript views** | Normal · Focus (hides tools) · Thinking (shows reasoning) · Verbose (expands every tool call). `Ctrl+Y` cycles them. |
| **Accounts** | See who you're signed in as (email, org, plan), log in (claude.ai, Console or SSO), log out, and keep several accounts as profiles you switch between. |
| **Local models** | `/local` lists the models on your PC (colibri, LM Studio, Ollama, or any Anthropic-compatible URL) and moves the chat onto one. `/claude` brings it back. The original chat is never changed. |
| **Your Claude** | Tell Claude your name, your work, how you like answers, plus custom instructions for dashboard chats. |
| **Themes** | Dark, light and high-contrast palettes, syntax-coloured code blocks (11 code themes), the Windows Terminal font, and import from VS Code, Cursor or Windsurf. |
| **Notifications & wellbeing** | Desktop notifications when a background chat finishes or needs you. Break reminders, a daily time limit and quiet hours. |
| **Remote Control** | One toggle makes the chat reachable from claude.ai and the mobile app. |
| **Responsive** | Panels fold away on narrow terminals. Mouse and keyboard both work. |

<table><tr>
<td><img src="docs/settings.png" alt="Settings"></td>
<td><img src="docs/skills.png" alt="Skills popup working for the second skill"></td>
</tr><tr>
<td align="center">Settings: every row edits the real file</td>
<td align="center"><code>/</code> suggestions for every skill in the message</td>
</tr><tr>
<td><img src="docs/settings-code.png" alt="Claude Code settings"></td>
<td><img src="docs/thinking-view.png" alt="Thinking transcript view"></td>
</tr><tr>
<td align="center">Claude Code settings</td>
<td align="center">Thinking view shows Claude's reasoning</td>
</tr></table>

## Install

You need **Python 3.10+** and the **[Claude Code CLI](https://code.claude.com/docs)** (`claude`), signed in.

```bash
# recommended
pipx install git+https://github.com/Alani11/claude-desktop-cli
claude-desktop-cli            # or: cdcli

# or with uv
uv tool install git+https://github.com/Alani11/claude-desktop-cli
```

From a clone (creates its own `.venv` on first run):

```bash
git clone https://github.com/Alani11/claude-desktop-cli && cd claude-desktop-cli
./run.sh          # macOS / Linux
.\run.ps1         # Windows (PowerShell)
```

**Just looking?** `claude-desktop-cli --demo` runs on built-in sample chats. No login is needed, and nothing of yours is read or written.

Use a large window (about 200×50 for all three columns). Narrow terminals hide the side panels. A terminal
with true colour (Windows Terminal, iTerm2, WezTerm, Kitty, Ghostty) looks best.

## Keys

| Key | | Key | |
|---|---|---|---|
| `Enter` | send | `Shift+Enter` / `Ctrl+J` | new line |
| `/` | commands & skills (anywhere) | `Tab` | insert suggestion |
| `Esc` | stop Claude / close | `Ctrl+N` | new chat |
| `Ctrl+K` | find a chat | `Ctrl+↑` `Ctrl+↓` | switch chat |
| `F2` / `Ctrl+,` | **Settings** | `Ctrl+O` `Ctrl+E` `Ctrl+P` | model · effort · permissions |
| `Ctrl+Y` | transcript view | `Ctrl+B` | right panel |
| `Ctrl+U` / `Ctrl+V` | attach / paste image | `Ctrl+D` | changes (diff) |
| `Ctrl+T` | open chat in the real CLI | `F1` | all shortcuts |
| `y` `a` `n` | allow · always · deny | `Ctrl+Q` | quit |

Commands handled in the dashboard: `/settings /account /local [name] /claude /instructions /view /new /model /effort /permissions /attach /diff /skills /usage /context /mcp /remote-control /help`.
Full-screen CLI commands (`/login /doctor /hooks /agents /plugin /memory …`) open the real `claude` in a new window.
Anything else, including your skills, is sent to Claude.

## What each setting writes

| Setting | Where |
|---|---|
| Personal instructions | `~/.claude/CLAUDE.md` |
| Auto memory | `settings.json` → `autoMemoryEnabled` |
| Output style | `settings.json` → `outputStyle` (built-ins + `~/.claude/output-styles/*.md`) |
| Default model / Advisor | `model` / `advisorModel` |
| Extended thinking / Auto-compact / Fast mode / Spinner tips | `alwaysThinkingEnabled` / `autoCompactEnabled` / `fastMode` / `spinnerTipsEnabled` |
| Default permission mode | `permissions.defaultMode` |
| Response language | `language` |
| Project instructions / settings | `<folder>/CLAUDE.md`, `<folder>/.claude/settings.json` |
| Branch prefix, status labels, transcript view, panels, notifications, wellbeing, theme, Your Claude, local servers | the dashboard's own `~/.claude-desktop-cli/config.json` (the desktop app keeps these in a private store) |
| Custom instructions (Your Claude) | `~/.claude-desktop-cli/system-prompt.md`, added to dashboard chats with `--append-system-prompt` |
| Terminal font | Windows Terminal `settings.json` → `profiles.defaults.font` (backup kept; files with comments are left alone) |
| Account profiles | `~/.claude-desktop-cli/profiles/<name>/`, used as that account's `CLAUDE_CONFIG_DIR` |

`settings.json` is the one the terminal `claude` uses too (`~/.claude`, or `CLAUDE_CONFIG_DIR`).
Every write is a read-modify-write: your hooks, plugins and other keys are kept. Before each write
the previous file is copied to `settings.json.cdcli-backup`, and a file that isn't valid JSON is never overwritten.

## Privacy & safety

- **No telemetry, and no servers of its own.** Everything runs locally through your `claude` CLI.
- Plan usage is read from `api.anthropic.com/api/oauth/usage` (the endpoint `/usage` uses), with the OAuth token
  from `~/.claude/.credentials.json`. The token goes only into that one request to Anthropic. It is never shown,
  logged, stored elsewhere or refreshed.
- The context meter and connector list come from a **read-only** `claude` process (`--no-session-persistence`, hooks off).
  It sends no prompts and spends no tokens.
- The desktop app's own session store is **never written**. Chats you start here and per-chat overrides live in `~/.claude-desktop-cli/`.
- Desktop-only MCP servers are merged into `~/.claude-desktop-cli/desktop-mcp.json` on your machine. That file can contain
  those servers' env values, so don't share it.

## Platforms

| | |
|---|---|
| Windows 10/11 | Main development platform: tested daily with the desktop app (MSIX and classic). |
| macOS / Linux | Should work. Desktop-app paths, clipboard (`pbpaste`/`pngpaste`, `wl-paste`, `xclip`) and new-terminal windows (Terminal.app, `x-terminal-emulator`, gnome-terminal, konsole, xterm) are handled, but less tested. Issues welcome. |

Without the desktop app, the sidebar lists your `claude` CLI chats from `~/.claude/projects`
(Settings → Appearance → *Terminal CLI sessions*).

On macOS, Claude Code keeps its login in the Keychain rather than `~/.claude/.credentials.json`, so the
**Plan usage** panel may show "unavailable" there. Chat, settings and context are unaffected.

## Local models

`/local` (or Settings → Local models) finds:

| Runtime | How it's found |
|---|---|
| colibri | `~/colibri`, server on `:8000` |
| LM Studio 0.4+ | the `lms` CLI: chat models from `lms ls`, port from `lms server status`. The model loads on first use |
| Ollama 0.14+ | `:11434` (`/api/tags`), started with `ollama serve` if needed |
| Anything else | Settings → Local models → *Add…*: `name http://host:port model-id [context]` (llama.cpp, vLLM, LiteLLM…) |

The server must speak Anthropic's `POST /v1/messages`. Claude Code then runs against it with a minimal prompt
(`--bare`, no MCP), so even 32k-context models work. The chat moves as a cleaned **copy**, trimmed to fit the
model's context. Switching back with `/claude` resumes the full original plus what was said locally.

<img src="docs/local-models.png" alt="/local model picker">

## Accounts

Settings → Account shows `claude auth status` (email, organisation, plan, login method, never a token).
*Log in…* runs `claude auth login` in a new window. *Switch…* picks a profile. Each extra profile is its own
Claude config folder, so it has its own login, settings and chat history. The dashboard restarts into it. If you set
`CLAUDE_CONFIG_DIR` yourself, that wins and profiles are off.

## Tested / not yet tested

Tested on Windows 11: colibri chats through `/local`, account status, logout (on a throwaway profile), switching
profiles, Windows toasts, break reminders, themes, Windows Terminal font writes (on a copy), and import from VS Code,
Cursor and Windsurf. **Not tested yet:** LM Studio with a chat model loaded, Ollama, custom endpoints, the real
browser sign-in and SSO, macOS/Linux notifications, and profiles on macOS (logins live in the Keychain there).
Ollama's context size is assumed to be 32k. Raise `OLLAMA_CONTEXT_LENGTH` if your setup uses less.

## Roadmap

Ideas and PRs welcome. Things that live only on Anthropic's servers (your claude.ai profile, reflections) are
linked from Settings rather than copied.

## FAQ

**Do skills typed mid-message actually run?** The dashboard sends your message as you wrote it. Claude Code
expands a `/command` at the *start* of a message. Skills named later in the text are seen by Claude, which loads them
with its Skill tool, the same as in the CLI.

**Does it use my plan or an API key?** Your claude.ai login, the same as the desktop app. `ANTHROPIC_API_KEY` is
removed for child processes so connectors stay visible.

**Something looks wrong.** Press `Ctrl+R` to reload live data, or run with `--no-probe` to rule out the background
CLI process. Then [open an issue](https://github.com/Alani11/claude-desktop-cli/issues).

## Contributing

PRs welcome. The code is small, plain Python on [Textual](https://textual.textualize.io):

```
cdcli/app.py              layout, chat flow, panels
cdcli/settings_screen.py  Settings, file editor, account menu
cdcli/config.py           safe reads/writes of Claude Code's files
cdcli/catalog.py          skills & commands found on disk
cdcli/chat.py, probe.py   stream-json driver for the claude CLI
cdcli/sources.py          sessions (desktop + CLI), identity, git
cdcli/usage.py            plan limits
```

`python -m cdcli --demo` is the quickest way to try a change without touching your real setup.
`python tests/test_core.py` runs the checks (CI runs them on Windows, macOS and Linux).

## License

MIT. Claude is a trademark of Anthropic, PBC. This project is independent and unofficial.
