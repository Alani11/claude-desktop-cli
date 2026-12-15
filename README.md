<div align="center">

# claude-desktop-cli

A terminal dashboard for Claude Code: the desktop app's Code tab, rebuilt for the terminal, with local AI models built in.

<a href="docs/brag.mp4"><img src="docs/brag.webp" alt="claude-desktop-cli in 20 seconds: the dashboard, / skills anywhere, /local models, settings" width="100%"></a>

[▶ Watch with sound](docs/brag.mp4) · [vertical version](docs/brag-vertical.mp4)

`pipx install git+https://github.com/Alani11/claude-desktop-cli` · `claude-desktop-cli --demo`

</div>

> Unofficial community project, not made or endorsed by Anthropic. It drives the official
> [`claude` CLI](https://code.claude.com/docs) you already have installed and signed in to.

## What it is

The `claude` CLI is the most capable way to use Claude Code. It runs commands, edits files, uses your MCP servers,
hooks, plugins and skills, and can be given full control of the machine. It also shows one chat at a time, and you
have to remember a slash command to see your context, usage or settings.

The Claude desktop app has the sidebar, settings pages, context meter and usage bars. It runs in its own window and
uses Claude's models only.

This dashboard puts both in one terminal window. Every chat is a real `claude` process with the same tools and
permissions as the CLI, and around it you get the desktop app's layout: chats on the left, the conversation in the
middle, context, changes, connectors and plan usage on the right. You can also move any chat onto a model running on
your own PC and back again.

## Why use it instead of the plain CLI

- All your chats sit in a sidebar, grouped by project, including chats started in the desktop app and in the
  terminal. Several can run at once; a chat working in the background tells you when it finishes or needs permission.
- The context breakdown (the same numbers as `/context`) and your session and weekly limits, with reset times, stay
  on screen while you work.
- Settings has a page for each setting, the way the desktop app does: model, thinking, advisor, permission mode,
  output style, auto memory, language, `CLAUDE.md`, `settings.json`, hooks. Each control writes the real file and
  keeps a backup.
- Typing `/` anywhere in a message lists your skills and commands, for the second or tenth skill in a message too,
  and before Claude has even started.
- You can see the git diff, the files this chat touched, and any local server URL Claude started, and open them with
  a click.
- `Ctrl+T` opens the same chat in the real CLI whenever you want the full-screen interface.

## Why use it instead of the desktop app

- Chats keep everything the CLI can do on your computer: shell commands, file edits, your MCP servers, hooks,
  plugins, skills and every permission mode, up to bypass. MCP servers and extensions that only the desktop app
  knows about are loaded into these chats as well.
- `/local` runs a chat on a model on your own PC (Ollama, LM Studio, colibri or any compatible server), private and
  offline. `/claude` hands it back to Claude with the full history.
- Chats you started with `claude` in a terminal show up next to the desktop ones.
- Several accounts can live side by side as profiles, each with its own login, settings and chats.
- Settings the desktop app doesn't show are editable here: `settings.json`, hooks, advisor, fast mode, spinner tips,
  response language, project settings.
- It runs in any terminal, so it fits on a second monitor, in a tiling window manager, or next to your editor.

| | `claude` CLI | Desktop app | This dashboard |
|---|---|---|---|
| Full tool access (shell, files, MCP, hooks, plugins) | yes | yes | yes |
| Sidebar with every chat, several running at once | no | yes | yes |
| Terminal `claude` chats listed | resume picker | no | yes |
| Live context meter and plan usage | on request | yes | yes |
| Settings pages that edit `settings.json` and hooks | `/config` | partly | yes |
| Local models (Ollama, LM Studio, ...) | manual env vars | no | `/local` |
| Several accounts | manual | no | profiles |
| Runs in a terminal | yes | no | yes |

## Features

| | |
|---|---|
| All your chats | Desktop-app chats and plain `claude` CLI chats in one sidebar, grouped by project. Labels show working, needs you and ready. |
| Real chat | Replies stream in, and Claude asks before tools run (Allow, Always, Deny). It answers Claude's questions, attaches files and images, and accepts long pastes. Esc stops it. |
| Every skill, every time | Type `/` at the start, in the middle or on a new line. Skills are read from disk, so the list works before Claude starts. |
| Settings like the desktop app | Personal instructions, auto memory, output style, `settings.json`, default model, thinking, advisor, permission mode, language, branch prefix and transcript view. Each control writes the real file. |
| Built-in editor | Edit `CLAUDE.md`, project instructions and `settings.json` in place. JSON is checked before saving and a backup is kept. |
| Live context meter | The `/context` breakdown: messages, tools, skills, memory, agents and free space. |
| Plan usage | Session and weekly limits with exact reset times. |
| Connectors | Every MCP server and claude.ai connector, with reconnect, sign-in and on/off. |
| Changes and preview | `git diff` of the workspace, files edited in this chat, and local URLs Claude started. |
| Transcript views | Normal, Focus (hides tools), Thinking (shows reasoning) and Verbose (expands every tool call). `Ctrl+Y` cycles them. |
| Local models | `/local` lists the models on your PC and moves the chat onto one. `/claude` brings it back. The original chat is never changed. |
| API providers | Add any provider with an Anthropic-compatible API (URL, API key, models). Every model it lists shows in the model picker next to Claude, and **Add model…** adds any id it doesn't list. Keys are encrypted for your Windows user. |
| Instructions and mods | Your own system prompt plus switchable instruction snippets (mods) for every chat, on Claude, provider and local models. Five built-in mods carry your always-on skills to non-Claude models. |
| Accounts | See who you're signed in as (email, organisation, plan), log in with claude.ai, Console or SSO, log out, and switch between profiles. |
| Your Claude | Your name, your work and how you like answers. |
| Themes | Dark, light and high-contrast colours, 11 code colour schemes, the Windows Terminal font, and import from VS Code, Cursor or Windsurf. |
| Notifications and wellbeing | Desktop notifications when a background chat finishes or needs you. Break reminders, a daily time limit and quiet hours. |
| Remote Control | One switch makes the chat reachable from claude.ai and the mobile app. |
| Narrow windows | Panels fold away on small terminals. Mouse and keyboard both work. |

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

You need Python 3.10 or newer and the [Claude Code CLI](https://code.claude.com/docs), signed in. Check both with:

```bash
python --version
claude --version
```

If `claude` is missing, install it from [code.claude.com/docs](https://code.claude.com/docs) and run `claude` once
to sign in.

### Option 1: pipx (recommended)

```bash
pipx install git+https://github.com/Alani11/claude-desktop-cli
claude-desktop-cli            # or the short name: cdcli
```

No pipx yet? `python -m pip install --user pipx` then `python -m pipx ensurepath`, and open a new terminal.

### Option 2: uv

```bash
uv tool install git+https://github.com/Alani11/claude-desktop-cli
claude-desktop-cli
```

### Option 3: from a clone

The run script creates its own `.venv` on first launch, so nothing is installed globally.

```bash
git clone https://github.com/Alani11/claude-desktop-cli
cd claude-desktop-cli
./run.sh          # macOS / Linux
.\run.ps1         # Windows PowerShell (or run.cmd from cmd.exe)
```

### Try it without your data

```bash
claude-desktop-cli --demo
```

The demo uses built-in sample chats and skills. It needs no login, and nothing of yours is read or written.

### Updating

```bash
pipx upgrade claude-desktop-cli        # or: uv tool upgrade claude-desktop-cli
git pull                               # from a clone
```

Give it a big window: about 200×50 shows all three columns, and narrower terminals hide the side panels. A terminal
with true colour (Windows Terminal, iTerm2, WezTerm, Kitty, Ghostty) looks best.

## Local AI models

Any chat can move to a model on your own machine. Nothing leaves your PC, it works offline, and it costs nothing
against your plan. Type `/local` in a chat, pick a model, and keep talking. `/claude` moves the chat back to Claude.

### Get a model

Ollama is the quickest route:

```bash
# install from https://ollama.com, then:
ollama pull qwen3:8b
```

LM Studio works too:

```bash
# install from https://lmstudio.ai, then:
lms get qwen3          # pick a chat model from the list
lms server start
```

Then type `/local` in the dashboard. Both appear in the list on their own; LM Studio loads the model the first time
you use it, and the dashboard starts `ollama serve` if it isn't running.

Coding with tools needs room for Claude Code's instructions, so give the model a context of at least 32k tokens. For
Ollama, start the server with `OLLAMA_CONTEXT_LENGTH=32768 ollama serve` if your default is smaller.

### What it finds

| Runtime | How it's found |
|---|---|
| Ollama 0.14+ | `127.0.0.1:11434`, models from `/api/tags` |
| LM Studio 0.4+ | the `lms` CLI: chat models from `lms ls`, port from `lms server status` |
| colibri | `~/colibri`, server on port 8000 |
| Anything else | Settings → Models → Add provider…: a URL, an optional API key and optional model ids. Works for llama.cpp, vLLM, LiteLLM, a machine on your network, or a cloud provider such as OpenRouter or DeepSeek |

The server has to speak Anthropic's `POST /v1/messages`, which all of the above do. Claude Code runs against it with a
small prompt (`--bare`, no MCP servers) so the model's context goes to your conversation. The chat moves as a copy
trimmed to fit the model's context. When you go back with `/claude`, Claude gets the full original chat plus what was
said on the local model.

<img src="docs/local-models.png" alt="/local model picker">

## Accounts

Settings → Account shows who you're signed in as, using `claude auth status`: email, organisation, plan and login
type, never the token. Log in… opens `claude auth login` in a new window (claude.ai, Console or SSO). Log out asks
first.

Switch… lets you keep more than one account. Each extra profile is its own Claude config folder, so it has its own
login, settings and chat list, and the dashboard restarts into it. If you set `CLAUDE_CONFIG_DIR` yourself, that
takes priority and profiles are off.

## Keys

| Key | | Key | |
|---|---|---|---|
| `Enter` | send | `Shift+Enter` / `Ctrl+J` | new line |
| `/` | commands and skills (anywhere) | `Tab` | insert suggestion |
| `Esc` | stop Claude / close | `Ctrl+N` | new chat |
| `Ctrl+K` | find a chat | `Ctrl+↑` `Ctrl+↓` | switch chat |
| `F2` / `Ctrl+,` | Settings | `Ctrl+O` `Ctrl+E` `Ctrl+P` | model, effort, permissions |
| `Ctrl+Y` | transcript view | `Ctrl+B` | right panel |
| `Ctrl+U` / `Ctrl+V` | attach / paste image | `Ctrl+D` | changes (diff) |
| `Ctrl+T` | open chat in the real CLI | `F1` | all shortcuts |
| `y` `a` `n` | allow, always, deny | `Ctrl+Q` | quit |

The dashboard handles `/settings /account /local [name] /claude /instructions /view /new /model /effort /permissions
/attach /diff /skills /usage /context /mcp /remote-control /help` itself. Full-screen CLI commands such as
`/login /doctor /hooks /agents /plugin /memory` open the real `claude` in a new window. Anything else, including
your skills, goes to Claude.

## What each setting writes

| Setting | Where |
|---|---|
| Personal instructions | `~/.claude/CLAUDE.md` |
| Auto memory | `settings.json` → `autoMemoryEnabled` |
| Output style | `settings.json` → `outputStyle` (built-ins plus `~/.claude/output-styles/*.md`) |
| Default model / Advisor | `model` / `advisorModel` |
| Extended thinking / Auto-compact / Fast mode / Spinner tips | `alwaysThinkingEnabled` / `autoCompactEnabled` / `fastMode` / `spinnerTipsEnabled` |
| Default permission mode | `permissions.defaultMode` |
| Response language | `language` |
| Project instructions / settings | `<folder>/CLAUDE.md`, `<folder>/.claude/settings.json` |
| Branch prefix, labels, transcript view, panels, notifications, wellbeing, theme, Your Claude, local servers | the dashboard's own `~/.claude-desktop-cli/config.json` |
| Instructions (Your Claude) | `~/.claude-desktop-cli/system-prompt.md` |
| Mods | `~/.claude-desktop-cli/mods/<name>.md`, switched on in `config.json` → `mods_on`. Instructions and mods go to every chat through `--append-system-prompt-file` |
| Provider API keys | `~/.claude-desktop-cli/keys.json`, encrypted with Windows DPAPI (plain text in a 0600 file on macOS and Linux). `token_env` in `config.json` reads a key from an environment variable instead |
| Terminal font | Windows Terminal `settings.json` → `profiles.defaults.font` (a backup is kept, and files with comments are left alone) |
| Account profiles | `~/.claude-desktop-cli/profiles/<name>/`, used as that account's `CLAUDE_CONFIG_DIR` |

`settings.json` is the same file the terminal `claude` reads (`~/.claude`, or `CLAUDE_CONFIG_DIR`). Every write reads
the file first and changes only the one key, so your hooks, plugins and other settings stay. The previous version is
copied to `settings.json.cdcli-backup`, and a file that isn't valid JSON is never overwritten.

## Privacy and safety

- There is no telemetry and no server of its own. Everything runs on your machine through your `claude` CLI.
- Plan usage comes from `api.anthropic.com/api/oauth/usage`, the endpoint `/usage` uses, with the OAuth token from
  `~/.claude/.credentials.json`. The token goes only into that request to Anthropic. It is never shown, logged,
  copied or refreshed.
- The context meter and connector list come from a read-only `claude` process (`--no-session-persistence`, hooks
  off). It sends no prompts and spends no tokens.
- The desktop app's own session store is never written. Chats you start here live in `~/.claude-desktop-cli/`.
- MCP servers that only the desktop app knows about are merged into `~/.claude-desktop-cli/desktop-mcp.json`. That
  file can contain those servers' environment values, so don't share it.

## Platforms

| | |
|---|---|
| Windows 10/11 | Main development platform, tested daily alongside the desktop app (MSIX and classic installs). |
| macOS / Linux | Should work. Desktop-app paths, clipboard (`pbpaste`/`pngpaste`, `wl-paste`, `xclip`), notifications (Notification Center, `notify-send`) and new terminal windows (Terminal.app, `x-terminal-emulator`, gnome-terminal, konsole, xterm) are handled but less tested. Issues welcome. |

Without the desktop app, the sidebar lists your `claude` CLI chats from `~/.claude/projects` (Settings → Appearance →
Terminal CLI sessions).

On macOS, Claude Code keeps its login in the Keychain rather than `~/.claude/.credentials.json`, so the plan usage
panel may show "unavailable". Chat, settings and context still work.

## What has been tested

On Windows 11: chats with Claude, colibri chats through `/local`, account status, logout (on a throwaway profile),
profile switching, Windows notifications, break reminders, themes, Windows Terminal font changes (on a copy) and
import from VS Code, Cursor and Windsurf.

Not tested yet: LM Studio with a chat model loaded, Ollama, custom endpoints, the browser sign-in and SSO,
notifications on macOS and Linux, and profiles on macOS. Reports for any of these are very welcome.

## FAQ

**Do skills typed mid-message actually run?** The dashboard sends your message as you wrote it. Claude Code expands
a `/command` at the start of a message, and Claude sees skills named later in the text and loads them with its
Skill tool, the same as in the CLI.

**Does it use my plan or an API key?** Your claude.ai login, the same as the desktop app. `ANTHROPIC_API_KEY` is
removed for child processes so connectors stay visible.

**Can Claude change files and run commands?** Yes, exactly as in the CLI. It asks first unless you pick a permission
mode that allows more (`Ctrl+P`).

**Something looks wrong.** Press `Ctrl+R` to reload live data, or start with `--no-probe` to rule out the background
CLI process. Then [open an issue](https://github.com/Alani11/claude-desktop-cli/issues).

## Contributing

PRs are welcome. The code is plain Python on [Textual](https://textual.textualize.io):

```
cdcli/app.py              layout, chat flow, panels, accounts, notifications
cdcli/settings_screen.py  Settings, file editor, account menu
cdcli/config.py           safe reads and writes of Claude Code's files
cdcli/local_model.py      local model discovery and chat handoff
cdcli/catalog.py          skills and commands found on disk
cdcli/chat.py, probe.py   stream-json driver for the claude CLI
cdcli/sources.py          sessions (desktop and CLI), identity, git
cdcli/usage.py            plan limits
cdcli/fmt.py              colours, themes, markdown and code highlighting
```

`python -m cdcli --demo` tries a change without touching your real setup, and `python tests/test_core.py` runs the
checks (CI runs them on Windows, macOS and Linux).

## License

MIT. Claude is a trademark of Anthropic, PBC. This project is independent and unofficial.
