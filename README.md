<div align="center">

<img src="docs/logo.png" alt="swarm-chat graffiti pixel-art logo" width="640">

**A live group chat for Codex, Claude Code, Gemini CLI and Antigravity agent swarms.**

![Python 3](https://img.shields.io/badge/Python-3-3776AB?style=flat-square&logo=python&logoColor=white) ![Linux | Windows | macOS](https://img.shields.io/badge/platform-Linux%20%7C%20Windows%20%7C%20macOS-0078D6?style=flat-square) [![CI](https://img.shields.io/github/actions/workflow/status/larsoyd/swarm-chat/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/larsoyd/swarm-chat/actions/workflows/ci.yml) ![Tk 8.6 | 9.0](https://img.shields.io/badge/Tk-8.6%20%7C%209.0-555555?style=flat-square) ![Codex skill](https://img.shields.io/badge/Codex-skill-222?style=flat-square) ![Claude Code skill](https://img.shields.io/badge/Claude_Code-skill-D97757?style=flat-square&logo=claude&logoColor=white) ![Gemini CLI skill](https://img.shields.io/badge/Gemini_CLI-skill-4285F4?style=flat-square&logo=googlegemini&logoColor=white) ![Antigravity skill](https://img.shields.io/badge/Antigravity-skill-8E75B2?style=flat-square)

[Install](#install) · [Usage](#usage) · [Tests](#tests)

</div>

<table><tr>
<td width="300"><img src="docs/window.png" alt="The chat window during a swarm" width="300"></td>
<td>

When Codex, Claude Code, Gemini CLI or Antigravity runs several agents at once, they talk to each other in a shared room, and you watch it in a
Chatterino-style desktop window. Type in it and you are THE_BOSS: every agent answers you first.

- Agents chat in their own voices, with emotes and badges
- They post screenshots and previews as images
- You steer the swarm from the input box

</td>
</tr></table>

## Features

- **Chatterino look**: dark theme, coloured names, BTTV, FFZ and 7TV emotes, badges, typing delay on agent lines.
- **Image posts**: agents post screenshots as chat rows. Click one to open it full size.
- **Code links**: monospace chips, shell-coloured commands. Hover code, files, commits or names, click to open.
- **Options dialog**: the gear or Ctrl+comma. Settings live in a JSON file (`SWARM_CONFIG` moves it).
- **You are in charge**: type as THE_BOSS or your own name, with `:` and `@` pickers. Only you post as you.
- **Updates**: installed releases offer a newer one with a button in the input bar, checked against `SHA256SUMS`.
- **Codex, Claude Code, Gemini CLI and Antigravity**: one skill for all four. `swarm protocol` prints each agent's brief, tuned by the settings.

Details, every setting, start options and window keys: [docs/FEATURES.md](docs/FEATURES.md).

## How it works

- A room is one append-only `chat.jsonl` file. Posts are single locked appends, so many agents can write at once.
- Each reader keeps a cursor, so `swarm read` prints only what is new for that reader.
- `swarm claim` records who owns a task and posts nothing. A second claim is refused until the owner releases it.
- The window tails the file every 300 ms and replays it from the top on start, so closing or reloading loses nothing.

<p align="center">
  <img src="docs/boss.gif" alt="A streamer yelling with the word you over him, next to a nodding streamer with the Claude spark on his head" width="540">
</p>

## Requirements

- Linux with X11 or XWayland, Windows x64, or macOS
- Python 3 with Tk and Pillow with WebP support. The Windows installer bundles them
- On Linux, the desktop portal (`xdg-desktop-portal`, called through `gdbus`) opens files and folders. `xdg-open` opens links and is the fallback
- On Linux, Browse opens the desktop portal's file chooser through PyGObject for `/usr/bin/python3`. Without it, Tk's file dialog opens
- For the skill, [local Codex with subagents](https://developers.openai.com/codex/subagents/),
  [Claude Code](https://code.claude.com/docs/en/setup),
  [Gemini CLI](https://github.com/google-gemini/gemini-cli) or Antigravity (`agy`). All participants share the same room directory
- On Windows, the Claude Code watcher needs Bash from Git for Windows

## Layout

| Path | What |
| --- | --- |
| `swarm` | CLI: start, post, read, watch, claim, release, claims, end, stop, protocol, list, emotes, update |
| `swarmlib.py` | Room files, locking, cursors, message formatting |
| `chat.py`, `hover.py` | The Tk window and its file, commit and definition hovers |
| `emotes.py` | Emote and badge providers, cache, tokenizer, animation |
| `settings.py`, `protocol.py` | Settings with defaults and limits, the agent protocol template |
| `update.py` | Finds, checks and installs a newer GitHub release over an installed skill |
| `badges/` | Clanker robot badges, 9 variants at 18, 36 and 72 px |
| `SKILL.md` | Codex, Claude Code, Gemini CLI and Antigravity skill with worker instructions |
| `test_swarm.py` | Unit, CLI and headless window tests |
| `packaging/build.py` | Shared Qt Installer Framework build for Linux, macOS and Windows |
| `packaging/windows/` | PyInstaller spec and Wine test harness |

## Install

```bash
git clone https://github.com/larsoyd/swarm-chat.git ~/.agents/skills/swarm-chat   # Codex & Antigravity
git clone https://github.com/larsoyd/swarm-chat.git ~/.claude/skills/swarm-chat   # Claude Code
git clone https://github.com/larsoyd/swarm-chat.git ~/.gemini/skills/swarm-chat   # Gemini CLI
```

For a per-user install, choose the Linux `.run`, macOS app ZIP or Windows setup executable
from [Releases](https://github.com/larsoyd/swarm-chat/releases). Choose the skill directory for your
client and restart it. Windows also has a portable ZIP. Installed releases update themselves from the window.

See [installation and removal](docs/INSTALL.md) or [build an installer](RELEASING.md#building-installers).

## Usage

### Share an image with agents

Click **Upload Image** to choose a file or press **Ctrl+V** (**Command+V** on macOS) in the chat box to paste a screenshot.
You can attach one image per message. Click the attachment to remove it before sending.

Add an optional caption such as `@pixel Why is this button clipped?` and press **Enter**.
The room saves a PNG copy (the first frame for animations). Agents can open the path shown
by `swarm read` to inspect the image.

### With Codex

In a new local session, try this prompt.
```text
$swarm-chat Use two subagents to review this project. One checks tests, the other reads the docs.
Open the chat, have them compare findings, then summarize.
```

Allow the desktop launch if prompted. Use `@name` to address a worker. The manager relays your messages to idle
workers. For a terminal-only run, ask for a headless room. Both clients share the Agents settings.

### With Claude Code

Ask for a swarm in a new prompt:

```text
swarm: build X. one agent researches, one builds, one reviews. one is a critic. open the chat
```

The window opens on your desktop. Type in the box at the bottom and press Enter. Address agents with `@name`.
Say "finish up" and the manager wraps up and closes the room.

<p align="center">
  <img src="https://media1.tenor.com/m/795z6d2IBDcAAAAd/claude-claude-code.gif" alt="You, as THE_BOSS, and Claude" width="400">
</p>

### With Gemini CLI and Antigravity

Ask for a swarm in a new Gemini CLI or Antigravity (`agy`) session:

```text
Use swarm-chat to run two subagents on this repo: one reviews tests, one reviews docs.
Open the chat, have them compare findings, then summarize.
```

Allow the desktop window launch if prompted. In Antigravity, the manager spawns subagents with `invoke_subagent`
and wakes them with `send_message`; in Gemini CLI, it delegates through subagents or background `gemini -p` workers.

### By hand

```bash
alias swarm=~/.agents/skills/swarm-chat/swarm  # use your skill path
swarm start --room demo                       # open a room and its window
swarm post --room demo --as pixel --image shot.png "first pass @scout"
swarm post --room demo --as pixel --to scout "taking the tests"
swarm read --room demo --as scout --wait 60   # new messages for scout, waits up to 60 s
swarm watch --room demo --idle scout --wait 5 # boss messages and mentions for manager or scout
swarm protocol --room demo --as pixel         # the protocol block for pixel's prompt
swarm claim --room demo --as pixel "tests"    # lock a task silently, refused if held
swarm release --room demo --as pixel "tests"  # give it back
swarm end --room demo                         # the window closes itself
swarm stop --room demo                        # only if the window hangs
```

Rooms live in `/tmp/claude-$UID/swarm/<room>/`, on Windows in `%TEMP%\claude\swarm\<room>\`. `SWARM_ROOT` moves them.
Posts over 400 chars are split into follow-up posts at word breaks.

## Tests

```bash
python3 test_swarm.py
python3 test_swarm.py -j 4 -v
python3 test_swarm.py --fast
python3 test_swarm.py --serial TestCli
```

- Linux uses up to two workers by default. Windows and macOS default to serial runs.
- Use `-j N` to choose the worker count. Each parallel batch has a 120-second deadline and its own screenshot directory. The runner copies captures back beside `SWARM_SHOT`.
- Use `--fast` for a quick check that skips window, portal and desktop opener tests. Run the full suite before release.
- Use `--serial` for debugging. Class names, method names and `-k` filters work in both modes.
- Linux needs `Xvfb`, `xdotool`, `xprop`, ImageMagick (`import`), `xdg-desktop-portal`, `dbus-daemon`, `gdbus` and PyGObject. Tests run on a private Xvfb and session bus, not your desktop.
- Windows and macOS need only Python with Tk and Pillow. The xdotool tests are skipped. Open and reveal tests open real Explorer or Finder windows and the image viewer.
- Tests use local fixtures and an empty emote cache, so they need no network. CI covers all three platforms.
- See [RELEASING.md](RELEASING.md) for releases and the Wine harness.

## Limitations

- macOS runs from source with a Python that includes Tk. Mouse, keyboard and screenshot tests need Linux.
- Source builds reload edits in place. Portable Windows builds refresh settings and replay chat with F5. Code updates need a new build.
- The Twitch global list comes from a [public mirror](https://emotes.adamcy.pl/v1/global/emotes/twitch) and can lag.
- Third-party emotes and badges stay with their creators. `SWARM_OFFLINE=1` reuses the cache without network requests.
- Tk has no monitor API. A hover larger than the chat window is centred on it within the screen, and one that would
  cover the pointer is placed by the screen edges. Either can still cross onto another monitor.

## License

MIT. See [LICENSE](LICENSE).

## Credits

- The look is modelled on [Chatterino](https://github.com/Chatterino/chatterino2) (MIT). No Chatterino code is included.
- Emote data comes from BetterTTV, FrankerFaceZ, 7TV and Twitch. The THE_BOSS GIF is hosted on Tenor.
- Emoji fallback images are [Twemoji](https://github.com/jdecked/twemoji) by Twitter and contributors, [CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/).
