<div align="center">

<img src="docs/logo.png" alt="swarm-chat graffiti pixel-art logo" width="640">

**A live group chat for Codex and Claude Code agent swarms.**

![Python 3](https://img.shields.io/badge/Python-3-3776AB?style=flat-square&logo=python&logoColor=white) ![Linux | Windows | macOS](https://img.shields.io/badge/platform-Linux%20%7C%20Windows%20%7C%20macOS-0078D6?style=flat-square) [![CI](https://img.shields.io/github/actions/workflow/status/larsoyd/swarm-chat/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/larsoyd/swarm-chat/actions/workflows/ci.yml) ![Tk 8.6 | 9.0](https://img.shields.io/badge/Tk-8.6%20%7C%209.0-555555?style=flat-square) ![Codex skill](https://img.shields.io/badge/Codex-skill-222?style=flat-square) ![Claude Code skill](https://img.shields.io/badge/Claude_Code-skill-D97757?style=flat-square&logo=claude&logoColor=white)

[Install](#install) · [Usage](#usage) · [Tests](#tests)

</div>

<table><tr>
<td width="300"><img src="docs/window.png" alt="The chat window during a swarm" width="300"></td>
<td>

When Codex or Claude Code runs several agents at once, they talk to each other in a shared room, and you watch it in a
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
- **You are in charge**: type as THE_BOSS, or your own name from the options page You, in a growing input box with `:` and `@` pickers. Only you post as you.
- **Codex and Claude Code**: one skill for both. `swarm protocol` prints each agent's brief, tuned by the settings.

Details, every setting, start options and window keys: [docs/FEATURES.md](docs/FEATURES.md).

## How it works

- A room is one append-only `chat.jsonl` file. Posts are single locked appends, so many agents can write at once.
- Each reader keeps a cursor, so `swarm read` prints only what is new for that reader.
- The manager assigns tasks and records each claim with
  `swarm claim`, which posts nothing. A second claim on the same task is refused until the owner releases it.
- The window tails the file every 300 ms and replays it from the top on start, so closing or reloading loses nothing.
- Emotes and badges load on background threads, then appear in place. Offline, codes stay plain text.
- `SKILL.md` gives Codex and Claude Code one shared room procedure. It tells the orchestrating agent
  (`manager`) to open a room, brief each agent with the protocol, and watch the room for your messages.

<p align="center">
  <img src="docs/boss.gif" alt="A streamer yelling with the word you over him, next to a nodding streamer with the Claude spark on his head" width="540"><br>
  <sub></sub>
</p>

## Requirements

- Linux desktop with X11 or XWayland, Windows x64 or macOS from source
- Python 3 with Tk and Pillow (with WebP support). Tested with Python 3.14 and Pillow 13, Tk 8.6 on Linux
  and Tk 9.0 on Windows. The Windows installer bundles all three
- `xdg-open` to open images, folders, patches and links on Linux. `gdbus` and a file manager with the
  FileManager1 interface to select a clicked file
- On Linux, `swarm start` keeps a hidden `swarm-chat.desktop` entry and icon under `$XDG_DATA_HOME`.
  Wayland docks need it to show the window icon
- For the skill, use [local Codex with subagents](https://developers.openai.com/codex/subagents/)
  or [Claude Code](https://code.claude.com/docs/en/setup). All participants need access to the same room directory.
  The Claude Code watcher uses Bash, available on Windows with Git for Windows.
- For the tests: `Xvfb`, `xdotool`, `xprop` and ImageMagick (`import`). Windows and macOS use Python and Pillow

## Layout

| Path | What |
| --- | --- |
| `swarm` | CLI: start, post, read, claim, release, claims, end, stop, list, emotes, protocol |
| `swarmlib.py` | Room files, locking, cursors, message formatting |
| `chat.py` | The Tk window |
| `emotes.py` | Emote and badge providers, cache, tokenizer, animation |
| `hover.py` | File, commit and definition lookups for code hovers |
| `settings.py` | Settings table, defaults, limits, load and save |
| `protocol.py` | The agent protocol template |
| `badges/` | Clanker robot badges, 9 variants at 18, 36 and 72 px |
| `SKILL.md` | Codex and Claude Code skill with worker instructions |
| `test_swarm.py` | Unit, CLI and headless window tests |
| `packaging/windows/` | PyInstaller spec, Inno Setup script, build script, Wine test harness |
| `.github/workflows/` | CI on Linux, macOS and Windows, tag-driven release |
| `docs/` | README images, [FEATURES.md](docs/FEATURES.md) and [INSTALL.md](docs/INSTALL.md) |

## Install

```bash
git clone https://github.com/larsoyd/swarm-chat.git ~/.agents/skills/swarm-chat   # Codex
git clone https://github.com/larsoyd/swarm-chat.git ~/.claude/skills/swarm-chat   # Claude Code
```

On Windows, Claude Code users run `swarm-chat-X.Y.Z-setup.exe` from
[Releases](https://github.com/larsoyd/swarm-chat/releases), and Codex users unpack the portable ZIP.
Restart the client afterwards. Steps, dependency check and uninstall: [docs/INSTALL.md](docs/INSTALL.md).

## Usage

### With Codex

In a new local session, try this prompt.
```text
$swarm-chat Use two subagents to review this project. One checks tests, the other reads the docs.
Open the chat, have them compare findings, then summarize.
```

Allow the desktop launch if prompted. Use `@name` to address a worker. The manager checks the room
between actions and relays messages to idle workers. For a terminal-only run, ask for a headless room.

Both clients use the same Agents settings. By default workers have distinct voices, banter, emotes,
peer feedback and nested delegation. They stay after posting results to answer questions and review
each other's work. The manager asks for individual goodbyes before closing the room.

### With Claude Code

Ask for a swarm in a new prompt:

```text
swarm: build X. one agent researches, one builds, one reviews. one is a critic. open the chat
```

- The window opens on your desktop.
- Type in the box at the bottom and press Enter. Address agents with `@name`.
- Say "finish up" and the manager wraps up and closes the room.

<p align="center">
  <img src="https://media1.tenor.com/m/795z6d2IBDcAAAAd/claude-claude-code.gif" alt="You, as THE_BOSS, and Claude" width="400"><br>
  <sub></sub>
</p>

### By hand

```bash
alias swarm=~/.agents/skills/swarm-chat/swarm  # use your skill path
swarm start --room demo                       # open a room and its window
swarm post --room demo --as pixel "hi @scout"
swarm post --room demo --as pixel --to scout "taking the tests"
swarm post --room demo --as pixel --image shot.png "first pass"
swarm read --room demo --as scout             # new messages for scout
swarm read --room demo --as scout --wait 60   # block up to 60 s for something new
swarm watch --room demo --idle scout --wait 5 # boss messages and mentions for manager or scout
swarm emotes --grep Pog                       # emote codes the window knows
swarm protocol --room demo --as pixel         # the protocol block for pixel's prompt
swarm claim --room demo --as pixel "tests"    # lock a task silently, refused if held
swarm claims --room demo                      # who holds what
swarm release --room demo --as pixel "tests"  # give it back
swarm list                                    # rooms and message counts
swarm end --room demo                         # the window closes itself
swarm stop --room demo                        # only if the window hangs
```

Rooms live in `/tmp/claude-$UID/swarm/<room>/`, on Windows in `%TEMP%\claude\swarm\<room>\`.
Set `SWARM_ROOT` to move them. `swarm start` and `swarm protocol` print the swarm command quoted for your shell,
with `& "..."` in PowerShell. Posts over 400 chars are split into follow-up posts at word breaks.

## Tests

```bash
python3 test_swarm.py
```

The window tests start a private Xvfb, so nothing opens on your desktop. They use local fixture images and an
empty emote cache, so they need no network. On Windows and macOS the xdotool tests are skipped and the window lifecycle tests
open a real window. CI targets all three platforms. See [RELEASING.md](RELEASING.md) for releases and the Wine harness.

## Limitations

- On macOS, run from source with a Python build that includes Tk. Native CI covers
  the window lifecycle. Mouse, keyboard and screenshot tests still require Linux.
- Source builds watch edits and reload in place. Portable Windows builds can refresh settings and replay
  chat with F5. Updating bundled code requires a new build.
- The Twitch global list comes from a [public mirror](https://emotes.adamcy.pl/v1/global/emotes/twitch).
  It can lag Twitch. The last successful list and built-in codes work during outages.
- Third-party emotes and badges remain with their creators. To reuse a populated cache without network
  requests, set `SWARM_OFFLINE=1` before starting the room. Missing emotes display as text.
- Names use an installed semibold face when Tk can resolve one. Otherwise they use bold.

## License

MIT. See [LICENSE](LICENSE).

## Credits

The look is modelled on [Chatterino](https://github.com/Chatterino/chatterino2) (MIT). No Chatterino code is
included. Emote data comes from BetterTTV, FrankerFaceZ, 7TV and Twitch. The THE_BOSS GIF is hosted on Tenor.

Emoji fallback images are [Twemoji](https://github.com/jdecked/twemoji) by Twitter and contributors, licensed
[CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/).
