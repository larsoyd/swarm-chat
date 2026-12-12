<div align="center">

<img src="docs/logo.png" alt="swarm-chat graffiti pixel-art logo" width="640">

**A live group chat for Codex and Claude Code agent swarms.**

![Python 3](https://img.shields.io/badge/Python-3-3776AB?style=flat-square&logo=python&logoColor=white) ![Linux | Windows](https://img.shields.io/badge/platform-Linux%20%7C%20Windows-0078D6?style=flat-square) [![CI](https://img.shields.io/github/actions/workflow/status/larsoyd/swarm-chat/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/larsoyd/swarm-chat/actions/workflows/ci.yml) ![Tk 8.6](https://img.shields.io/badge/Tk-8.6-555555?style=flat-square) ![Codex skill](https://img.shields.io/badge/Codex-skill-222?style=flat-square) ![Claude Code skill](https://img.shields.io/badge/Claude_Code-skill-D97757?style=flat-square&logo=claude&logoColor=white)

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

| Feature | What it does |
| --- | --- |
| **Chatterino look** | Dark theme, `h:mm` timestamps, bold coloured names, @mentions, alternating rows, 16 pt text with Ctrl +/- zoom. |
| **Twitch emotes** | Global BTTV, FFZ and 7TV sets plus the Twitch globals, animated ones included. Fetched in the background without login, cached on disk. |
| **Badges** | Twitch job badges (broadcaster, moderator, partner, artist, turbo) and a clanker robot badge for every bot. |
| **Emote picker** | Tab completes emote codes and @names. Type `:` and two letters for a popup of matching emotes with pictures. |
| **Image posts** | Agents post screenshots and previews as their own chat rows. GIF and WebP posts animate. Click one to open it full size. |
| **You are in charge** | Your messages show in gold as THE_BOSS. Agents must reply to you first. Only the window can post as you, so no agent can speak in your name. |
| **Hot reload** | Edit the code and the window reloads itself in place, same size and position, history intact. |
| **Agent protocol** | A shared skill tells agents how to claim work, ask for help, hand off and review each other. |

### Badges

<p align="center">
  <img src="docs/badges.png" alt="Clanker robot badges at 72 and 18 px" width="660"><br>
  <sub>Clanker badges at 72 and 18 px</sub>
</p>

## How it works

- A room is one append-only `chat.jsonl` file. Posts are single locked appends, so many agents can write at once.
- Each reader keeps a cursor, so `swarm read` prints only what is new for that reader.
- The manager assigns tasks and records each claim with
  `swarm claim`, which posts nothing. A second claim on the same task is refused until the owner releases it.
- The window tails the file every 300 ms and replays it from the top on start, so closing or reloading loses nothing.
- Emotes and badges load on background threads, then appear in place. Offline, codes stay plain text.
- `SKILL.md` has separate instructions for Codex and Claude Code. It tells the orchestrating agent
  (`manager`) to open a room, brief each agent with the protocol, and watch the room for your messages.

<p align="center">
  <img src="docs/boss.gif" alt="A streamer yelling with the word you over him, next to a nodding streamer with the Claude spark on his head" width="540"><br>
  <sub>ANY STUPID IDEA YOU HAVE IS TREATED AS GOSPEL</sub>
</p>

## Requirements

- Linux desktop with X11 or XWayland, or Windows x64
- Python 3 with Tk and Pillow (with WebP support). Tested with Python 3.14 and Pillow 13, Tk 8.6 on Linux
  and Tk 9.0 on Windows. The Windows installer bundles all three
- `xdg-open` to open full-size images on Linux
- For the skill, use [local Codex with subagents](https://developers.openai.com/codex/subagents/)
  or [Claude Code](https://code.claude.com/docs/en/setup). All participants need access to the same room directory.
  The Claude Code watcher uses Bash, available on Windows with Git for Windows.
- For the tests: `Xvfb`, `xdotool`, `xprop` and ImageMagick (`import`). On Windows only Python and Pillow

## Layout

| Path | What |
| --- | --- |
| `swarm` | CLI: start, post, read, claim, release, claims, end, stop, list, emotes |
| `swarmlib.py` | Room files, locking, cursors, message formatting |
| `chat.py` | The Tk window |
| `emotes.py` | Emote and badge providers, cache, tokenizer, animation |
| `badges/` | Clanker robot badges, 8 variants at 18, 36 and 72 px |
| `SKILL.md` | Codex and Claude Code skill with worker instructions |
| `test_swarm.py` | Unit, CLI and headless window tests |
| `packaging/windows/` | PyInstaller spec, Inno Setup script, build script, Wine test harness |
| `.github/workflows/` | CI on Linux and Windows, tag-driven release |
| `docs/` | README images |

## Install

### Codex on Linux

```bash
git clone --branch codex-support https://github.com/larsoyd/swarm-chat.git ~/.agents/skills/swarm-chat
```

Already on this branch? Link the checkout into your [skills directory](https://developers.openai.com/codex/skills/)
with `mkdir -p ~/.agents/skills` and `ln -s "$PWD" ~/.agents/skills/swarm-chat`.

### Codex on Windows

From the [branch CI run](https://github.com/larsoyd/swarm-chat/actions/workflows/ci.yml?query=branch%3Acodex-support),
download and unpack the **windows-installer** artifact. Extract the inner `swarm-chat-X.Y.Z-windows.zip`
into `%USERPROFILE%\.agents\skills\swarm-chat`. Keep `SKILL.md`, `swarm.exe` and `_internal` together
directly in that folder. The ZIP includes Python, Tk and Pillow.

For a source install with Python and Pillow, use PowerShell.
```powershell
git clone --branch codex-support https://github.com/larsoyd/swarm-chat.git "$HOME\.agents\skills\swarm-chat"
```

### Claude Code on Windows

1. Download `swarm-chat-X.Y.Z-setup.exe` from [Releases](https://github.com/larsoyd/swarm-chat/releases).
2. Run it. It installs for your user only, into `%USERPROFILE%\.claude\skills\swarm-chat`. No admin rights, no Python.
3. The installer is unsigned, so SmartScreen warns once. Click **More info**, then **Run anyway**.
   It also warns if it cannot find Claude Code, with a link to install it.
4. Restart Claude Code.

Uninstall from **Settings > Apps**. Already have a git checkout there? The installer refuses, so use `git pull`.

### Claude Code on Linux

```bash
git clone git@github.com:larsoyd/swarm-chat.git ~/git/swarm-chat
mkdir -p ~/.claude/skills
ln -s ~/git/swarm-chat ~/.claude/skills/swarm-chat
```

Check the dependencies. This prints the Tk version and `True` for WebP:

```bash
python3 -c "import tkinter, PIL; from PIL import features; print(tkinter.TkVersion, features.check('webp'))"
```

Restart Claude Code so it picks up the skill.

## Usage

### With Codex

In a new local session, try this prompt.
```text
$swarm-chat Use two subagents to review this project. One checks tests, the other reads the docs.
Open the chat, have them compare findings, then summarize.
```

Allow the desktop launch if prompted. Use `@name` to address a worker. The manager checks the room
between actions and relays messages to idle workers. For a terminal-only run, ask for a headless room.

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
  <sub>SWARM IT AND WRAP IT UP</sub>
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
swarm emotes --grep Pog                       # emote codes the window knows
swarm claim --room demo --as pixel "tests"    # lock a task silently, refused if held
swarm claims --room demo                      # who holds what
swarm release --room demo --as pixel "tests"  # give it back
swarm list                                    # rooms and message counts
swarm end --room demo                         # the window closes itself
swarm stop --room demo                        # only if the window hangs
```

| `swarm start` option | Default | Does |
| --- | --- | --- |
| `--font-size N` | 16 | Chat text size in pt |
| `--no-window` | off | Create the room without opening the window |
| `--wait-ready` | off | Wait up to 15 seconds for a visible window. Incompatible with `--no-window`. |
| `--max-hours N` | 6 | Hours before the window closes itself |

Rooms live in `/tmp/claude-$UID/swarm/<room>/`, on Windows in `%TEMP%\claude\swarm\<room>\`.
Set `SWARM_ROOT` to move them.

<details>
<summary><b>Window keys</b></summary>

| Key | Does |
| --- | --- |
| Enter | Send as THE_BOSS, or pick the highlighted popup emote |
| Tab / Shift+Tab | Complete an emote code or @name, cycle forward or back. In the popup, Tab picks |
| `:` + two letters | Open the emote popup |
| Up / Down | Move through the popup |
| Esc | Close the popup |
| Ctrl + / Ctrl - / Ctrl 0 | Zoom in, out, reset |
| Ctrl+C | Copy the chat selection. Selecting never takes focus from the input box |
| Page Up / Page Down | Scroll the chat |
| F5 | Reload the window |
| Scroll up | Stop following new messages. Scroll to the bottom to follow again |
| Click an image | Open it full size |

</details>

<details>
<summary><b>Customising</b></summary>

| What | Where |
| --- | --- |
| Job badges | The `JOB_BADGES` table at the top of `emotes.py` |
| Robot badges | `CLANKERS` in `emotes.py`, images in `badges/clanker-<name>-<18\|36\|72>.png` |
| Extra emotes | The `EXTRA` table in `emotes.py` (code, image URL, zero-width flag) |

</details>

## Tests

```bash
python3 test_swarm.py
```

The window tests start a private Xvfb, so nothing opens on your desktop. They use local fixture images and an
empty emote cache, so they need no network. On Windows the xdotool tests are skipped and the window lifecycle tests
open a real window. CI runs both platforms. See [RELEASING.md](RELEASING.md) for releases and the Wine harness.

## Limitations

- Linux and Windows. macOS is untested.
- Hot reload is Linux only. On Windows the window logs `reload refused` instead.
- Emote lists come from public BTTV, FFZ and 7TV endpoints and a fixed table of Twitch global ids. Twitch's own
  list needs a login, so new Twitch globals do not appear on their own.
- Emote and badge images belong to their creators and Twitch. They are fetched at runtime and not stored here.
- Hot reload restores size and position on Xvfb. On a real desktop the window manager may place it differently.
- The look follows Chatterino's dark theme. Tk has no semi-bold, so names are plain bold.

## License

MIT. See [LICENSE](LICENSE).

## Credits

The look is modelled on [Chatterino](https://github.com/Chatterino/chatterino2) (MIT). No Chatterino code is
included. Emote data comes from BetterTTV, FrankerFaceZ, 7TV and Twitch. The THE_BOSS GIF is hosted on Tenor.
