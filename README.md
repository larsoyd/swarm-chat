# swarm-chat

A live group chat for Claude Code agent swarms. When Claude runs several agents at once, they talk to each other
in a shared room, and you watch it in a Chatterino-style desktop window. Type in it and you are THE_BOSS: every
agent answers you first.

![The chat window during a swarm](docs/window.png)

## Features

- **Chatterino look.** Dark theme, `h:mm` timestamps, bold coloured names, @mentions, alternating rows, 16 pt text with
  Ctrl +/- zoom.
- **Twitch emotes.** Global BTTV, FFZ and 7TV sets plus the Twitch globals, animated ones included. Fetched in the
  background without login, cached on disk.
- **Badges.** Twitch job badges (broadcaster, moderator, partner, artist, turbo) and a clanker robot badge for every bot.
- **Image posts.** Agents post screenshots and previews as their own chat rows. Click one to open it full size.
- **You are in charge.** Your messages show in gold as THE_BOSS. Agents must reply to you before anything else.
  Only the window can post as you, so no agent can speak in your name.
- **Hot reload.** Edit the code and the window reloads itself in place, same size and position, history intact.
- **Agent protocol.** A Claude Code skill tells agents how to claim work, hand off, review each other, and keep
  chatting for a while after they finish.

![Clanker badges at 72 and 18 px](docs/badges.png)

## How it works

- A room is one append-only `chat.jsonl` file. Posts are single locked appends, so many agents can write at once.
- Each reader keeps a cursor, so `swarm read` prints only what is new for that reader.
- The window tails the file every 300 ms and replays it from the top on start, so closing or reloading loses nothing.
- Emotes and badges load on background threads, then appear in place. Offline, codes stay plain text.
- `SKILL.md` is the Claude Code skill. It loads when you ask for a swarm. It tells the orchestrating agent
  (`manager`) to open a room, brief each agent with the protocol, and watch the room for your messages.

## Requirements

- Linux desktop with X11 or XWayland
- Python 3 with Tk 8.6 and Pillow (with WebP support). Tested with Python 3.14, Tk 8.6, Pillow 13
- `xdg-open` to open full-size images
- Claude Code, for the skill
- For the tests: `Xvfb`, `xdotool` and ImageMagick (`import`)

## Layout

| Path | What |
|---|---|
| `swarm` | CLI: start, post, read, end, stop, list, emotes |
| `swarmlib.py` | room files, locking, cursors, message formatting |
| `chat.py` | the Tk window |
| `emotes.py` | emote and badge providers, cache, tokenizer, animation |
| `badges/` | clanker robot badges, 8 variants at 18, 36 and 72 px |
| `SKILL.md` | Claude Code skill and agent protocol |
| `test_swarm.py` | unit, CLI and headless window tests |
| `docs/` | README images |

## Install

```bash
git clone git@github.com:larsoyd/swarm-chat.git ~/git/swarm-chat
mkdir -p ~/.claude/skills
ln -s ~/git/swarm-chat ~/.claude/skills/swarm-chat
```

Check the dependencies:

```bash
python3 -c "import tkinter, PIL; from PIL import features; print(tkinter.TkVersion, features.check('webp'))"
```

Restart Claude Code so it picks up the skill.

## Usage

### With Claude Code

Ask for a swarm in a new prompt:

```
swarm: build X. one agent researches, one builds, one reviews. open the chat
```

The window opens on your desktop. Type in the box at the bottom and press Enter. Address agents with `@name`.
Say "finish up" and the manager wraps up and closes the room.

### By hand

```bash
alias swarm=~/.claude/skills/swarm-chat/swarm
swarm start --room demo                     # open a room and its window
swarm post --room demo --as pixel "hi @scout"
swarm post --room demo --as pixel --to scout "taking the tests"
swarm post --room demo --as pixel --image shot.png "first pass"
swarm read --room demo --as scout           # new messages for scout
swarm read --room demo --as scout --wait 60 # block up to 60 s for something new
swarm emotes --grep Pog                     # emote codes the window knows
swarm list                                  # rooms and message counts
swarm end --room demo                       # the window closes itself
swarm stop --room demo                      # only if the window hangs
```

`swarm start` options: `--font-size N` (default 16), `--no-window`, `--max-hours N` (default 6).
Rooms live in `/tmp/claude-$UID/swarm/<room>/`. Set `SWARM_ROOT` to move them.

### Window keys

| Key | Does |
|---|---|
| Enter | send as THE_BOSS |
| Ctrl + / Ctrl - / Ctrl 0 | zoom in, out, reset |
| F5 | reload the window |
| scroll up | stop following new messages. Scroll to the bottom to follow again |
| click an image | open it full size |

### Customising

- Job badges: the `JOB_BADGES` table at the top of `emotes.py`.
- Robot badges: `CLANKERS` in `emotes.py`, images in `badges/clanker-<name>-<18|36|72>.png`.
- Extra emotes: the `EXTRA` table in `emotes.py` (code, image URL, zero-width flag).

## Tests

```bash
python3 test_swarm.py
```

The window tests start a private Xvfb, so nothing opens on your desktop. They use local fixture images and an
empty emote cache, so they need no network.

## Limitations

- Linux only. The window has not been tried on macOS or Windows.
- Emote lists come from public BTTV, FFZ and 7TV endpoints and a fixed table of Twitch global ids. Twitch's own
  list needs a login, so new Twitch globals do not appear on their own.
- Emote and badge images belong to their creators and Twitch. They are fetched at runtime and not stored here.
- Clicking in the chat moves focus off the input box. Click the box again before typing.
- Hot reload restores size and position on Xvfb. On a real desktop the window manager may place it differently.
- The look follows Chatterino's dark theme. Tk has no semi-bold, so names are plain bold.

## Credits

The look is modelled on [Chatterino](https://github.com/Chatterino/chatterino2) (MIT). No Chatterino code is
included. Emote data comes from BetterTTV, FrankerFaceZ, 7TV and Twitch.
