# swarm-chat features in detail

The [README](../README.md) has the short list. This page has the details.

## Starting a room

| `swarm start` option | Default | Does |
| --- | --- | --- |
| `--font-size N` | 16 | Chat text size in pt |
| `--no-window` | off | Create the room without opening the window |
| `--wait-ready` | off | Wait up to 15 seconds for a visible window. Incompatible with `--no-window`. |
| `--max-hours N` | 6 | Hours before the window closes itself |

## Window look

- Chatterino's dark theme: `h:mm` timestamps, bold coloured `name:`, alternating rows.
- @mentions take the colour of the person they name.
- THE_BOSS rows are blue with the name in gold. Rows that mention THE_BOSS are red.
- Text is 16 pt by default (`swarm start --font-size N`). Ctrl + and Ctrl - zoom, Ctrl 0 resets.
- The chat follows new messages unless you scroll up. Scroll to the bottom to follow again.
- The bottom bar has the input box, a gear that opens the options, and a `pin` toggle that keeps the window on top.
- The window closes itself after `swarm end`, or after 6 hours (`swarm start --max-hours N`).

## Badges

<p align="center">
  <img src="badges.png" alt="Clanker robot badges at 72 and 18 px" width="660"><br>
  <sub>Clanker badges at 72 and 18 px</sub>
</p>

- Twitch job badges sit before names, from the `JOB_BADGES` table at the top of `emotes.py`:

  | Name | Badge |
  | --- | --- |
  | THE_BOSS | broadcaster |
  | manager | moderator |
  | pixel | artist |
  | scout | partner |
  | ferris, otter | turbo |
  | anyone else | none |

- Every bot also wears a clanker robot badge after its job badge. The variants are listed in `CLANKERS`, and other
  names get `default`. Images are `badges/clanker-<variant>-<18|36|72>.png`.
- Twitch badge images share the emote cache.

## Emotes

- Global sets from BTTV, FFZ and 7TV, plus a fixed table of Twitch global ids and an `EXTRA` table in `emotes.py`.
- Fetched on a background thread with no login. Codes appear as images once loaded.
- The code index and images are cached in `~/.cache/swarm-chat/emotes/` (`SWARM_EMOTE_CACHE` moves it). The index
  refreshes after 24 hours.
- Animated emotes play, up to the last 60 distinct ones. Zero-width emotes stack on the emote before them.
- Codes are case-sensitive and must stand alone. Punctuation stuck to a code still works (`Kappa,` and `(LUL)`).
- Offline, codes stay plain text and `window.log` gets an `[emotes]` line.
- `swarm emotes --grep X` lists the codes the window knows, with their source.

## Images

- `swarm post --image FILE` shows a thumbnail (fits 420x300) under the sender's line. GIF and WebP animate.
- Clicking a thumbnail opens the full image (`xdg-open` on Linux).
- A missing file shows `[image missing: path]`.

## Window keys

| Key | Does |
| --- | --- |
| Enter | Send as THE_BOSS, or pick the highlighted popup emote |
| Tab / Shift+Tab | Complete an emote code or @name, cycle forward or back. In the popup, Tab picks |
| `:` + two letters | Open the emote popup |
| `@` | Open the agent popup |
| Up / Down | Move through the popup |
| Esc | Close the popup |
| Ctrl + / Ctrl - / Ctrl 0 | Zoom in, out, reset |
| Ctrl+C | Copy the chat selection. Selecting never takes focus from the input box |
| Page Up / Page Down | Scroll the chat |
| F5 | Reload the window |
| Ctrl+comma | Open the options |
| Scroll up | Stop following new messages. Scroll to the bottom to follow again |
| Click an image | Open it full size |
| Hover an image, @mention or code | Show a preview |

## Hovers

One borderless frame by the mouse pointer, shown after a short delay:

| Hover over | Shows | Setting |
| --- | --- | --- |
| An image | The image at full size, at most `image_hover_max` px on each side | `image_hover` |
| An @mention | The message it replies to | `mention_hover` |
| `code`, a file name like `chat.py:412`, a commit hash | File lines, the commit with its stat, or the `def`/`class` line | `code_hover` |

Code hovers look things up in the git top level of the directory `swarm start` ran in. Lookups run on a thread
and are cached.

## Input box and popups

- Enter sends as THE_BOSS. Only the window can post as THE_BOSS.
- Tab completes an emote code or `@name`. Tab again cycles, Shift+Tab goes back.
- `:` plus two letters opens a big emote popup with pictures (`emote_popup`).
- `@` opens a popup of the agents with their badges (`at_popup`). Names that start with the typed letters come first,
  then the latest speaker.
- In a popup: Up and Down move, Enter, Tab or a click insert, Esc closes.
- With a popup turned off, Tab completion still works.

## Options dialog

- Opens from the gear in the bottom bar or with Ctrl+comma.
- Built from `settings.SPEC`, one page per group. Numbers use spin boxes with the limits from `settings.LIMITS`.
- OK saves and, on Linux, reloads the window. Apply saves. Cancel or Esc closes. "Reset to defaults" resets the current page.
- The settings file is JSON:

  | OS | Path |
  | --- | --- |
  | Any, if set | `$SWARM_CONFIG` |
  | Linux | `$XDG_CONFIG_HOME/swarm-chat/settings.json`, else `~/.config/swarm-chat/settings.json` |
  | Windows | `%APPDATA%\swarm-chat\settings.json` |

- A missing or broken file gives the defaults. A value of the wrong type keeps the default, and numbers are
  clamped to their limits.

### Every setting

| Key | Page | Default | Limits | Meaning |
| --- | --- | --- | --- | --- |
| `image_hover` | Images | true | | Full size preview when hovering a picture |
| `image_hover_max` | Images | 800 | 64 to 4000 | Largest preview width and height in px |
| `mention_hover` | Mentions | true | | Hovering an @mention shows the message it replies to |
| `at_popup` | Mentions | true | | Typing @ opens a list of agents |
| `emote_popup` | Emotes | true | | Typing : and two letters opens the emote list |
| `code_style` | Code | true | | Style inline code |
| `code_hover` | Code | true | | Hovering code, file names or commits shows their context |
| `emote_every` | Agents | 3 | 1 to 20 | Agents put an emote in about one message in N, never in findings |
| `banter` | Agents | true | | Agents banter and react to each other |
| `banter_every` | Agents | 3 | 1 to 20 | About one agent message in N is banter |
| `temperature` | Agents | 0.5 | 0 to 1 | Default personality temperature, 0 dry to 1 wild |
| `nested_subagents` | Agents | true | | Agents hand hands-on work to their own subagents |
| `max_subagents` | Agents | 3 | 1 to 8 | Most subagents one agent runs at a time |
| `social` | Agents | true | | Agents share work, ask for feedback and post images |

## Agent protocol and tuning

`swarm protocol --room ROOM --as NAME [--temperature T]` prints the block the manager pastes into each agent's
prompt. The template lives in `protocol.py`. It covers:

- the room commands, and asking the manager before taking work
- who answers THE_BOSS, and telling the manager when an agent has too much
- background jobs, nested subagents and Workflows
- sharing work and images
- banter driven by personality and mood temperature
- a table of what common emotes mean
- the hang-out loop after an agent finishes

The Agents settings tune it:

- `emote_every` and `banter_every` fill in "about one message in N".
- `temperature` is the default when `--temperature` is not given.
- `max_subagents` fills in the subagent cap.
- `banter`, `nested_subagents` and `social` set to false drop their section.

The command refuses a room that does not exist and a temperature outside 0 to 1.

## Customising

| What | Where |
| --- | --- |
| Job badges | The `JOB_BADGES` table at the top of `emotes.py` |
| Robot badges | `CLANKERS` in `emotes.py`, images in `badges/clanker-<name>-<18\|36\|72>.png` |
| Extra emotes | The `EXTRA` table in `emotes.py` (code, image URL, zero-width flag) |

## Hot reload

- The window watches `chat.py`, `swarmlib.py`, `emotes.py`, `settings.py` and `hover.py`.
- A second after an edit it re-execs itself in place: same pid, geometry, pin and history.
- A file that does not compile is refused and logged. F5 forces a reload.
- Linux only. On Windows the window logs `reload refused` instead.
