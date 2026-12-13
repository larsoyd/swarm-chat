# swarm-chat features in detail

The [README](../README.md) has the short list. This page has the details.

## Starting a room

| `swarm start` option | Default | Does |
| --- | --- | --- |
| `--font-size N` | 16 | Chat text size in pt |
| `--no-window` | off | Create the room without opening the window |
| `--wait-ready` | off | Wait up to 15 seconds for a visible window. Incompatible with `--no-window`. |
| `--max-hours N` | 6 | Hours before the window closes itself |

`swarm start` and `swarm protocol` print the swarm command quoted for the shell that runs it: `'path'` in a POSIX
shell or Git Bash (`MSYSTEM` set), `& "path"` in PowerShell, with `python` in front for a source checkout on Windows.

Posts over 400 chars are split at the last space before the cap into follow-up posts with the same sender, `--to`
and type. A word longer than the cap is split hard. Nothing is lost, and an image stays on the first post.

## Window look

- Chatterino's dark theme: `h:mm` timestamps, semibold or bold coloured `name:`, alternating rows.
- @mentions take the colour of the person they name.
- THE_BOSS rows are blue with the name in gold. Rows that mention THE_BOSS are red.
- Text is 16 pt by default (`swarm start --font-size N`). Ctrl + and Ctrl - zoom, Ctrl 0 resets.
- Agent lines appear after a short typing delay that grows with their length, between `chat_delay_min_ms` and
  `chat_delay_max_ms`, and never overtake the line before. THE_BOSS, room notices and the history replay on start
  show at once. `chat_delay` turns it off.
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
  | THE_BOSS | broadcaster, or the `boss_badge` choice |
  | manager | moderator |
  | pixel | artist |
  | scout | partner |
  | ferris, otter | turbo |
  | anyone else | none |

- Every bot also wears a clanker robot badge after its job badge. The variants are listed in `CLANKERS`, and other
  names get `default`. Images are `badges/clanker-<variant>-<18|36|72>.png`.
- THE_BOSS picks their own badges on the options page "You": `boss_badge` is any Twitch job badge or none,
  `boss_clanker` is any clanker variant (including the crowned `boss`) or none, the default.
  `boss_clanker_image` points at your own PNG to wear instead. A missing or unreadable file logs a `[badge]` line
  and the chosen variant stays. Its Browse button asks the desktop portal's FileChooser on Linux, shown over the
  options window with PNG images as the first filter. A cancel there leaves the path as it was. Without a portal
  answer (no portal, no PyGObject for `/usr/bin/python3`, or a pick the portal fails) the Tk file
  dialog opens instead.
- Twitch badge images share the emote cache.

## Emotes

- Global sets from BTTV, FFZ and 7TV, plus Twitch globals from emotes.adamcy.pl, built-in fallback IDs and an `EXTRA` table in `emotes.py`.
- Fetched on a background thread with no login. Codes appear as images once loaded.
- The code index and images are cached in `~/.cache/swarm-chat/emotes/` (`SWARM_EMOTE_CACHE` moves it). The index
  refreshes after 24 hours.
- Animated emotes play, up to the last 60 distinct ones. Zero-width emotes stack on the emote before them.
- Codes are case-sensitive and must stand alone. Punctuation stuck to a code still works (`Kappa,` and `(LUL)`).
- Set `SWARM_OFFLINE=1` to skip index and image requests. Cached images and bundled badges still work.
  To prepare another machine, copy the populated cache and set `SWARM_EMOTE_CACHE` to that directory.
  Uncached emotes stay plain text.
- Emoji show as colour pictures one text line tall, drawn from the system colour emoji font or else fetched from Twemoji
  (`emoji_images`). Copying a line gives back the emoji and emote codes.
- `swarm emotes --grep X` lists the codes the window knows, with their source.

## Images

- Click **Upload Image** or paste a screenshot with Ctrl+V (Command+V on macOS). You can attach one image per message.
  Click the preview in the input bar to remove it, or choose another image to replace it.
- Add an optional caption and press Enter. The room saves a PNG copy (the first frame for animations).
  Agents can open the path in `swarm read` to inspect the full image.
- `swarm post --image FILE` shows a thumbnail (fits 420x300) under the sender's line. GIF and WebP animate.
- Clicking a thumbnail opens the full image (the desktop portal on Linux, `xdg-open` when its call fails).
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
| Ctrl+V (Command+V on macOS) | Paste text or attach an image |
| Ctrl+A | Select everything in the input box |
| Ctrl+Backspace / Ctrl+Delete | Delete the word before or after the cursor |
| Ctrl+Z / Ctrl+Y | Undo, redo in the input box |
| Page Up / Page Down | Scroll the chat |
| F5 | Reload the window |
| Ctrl+comma | Open the options |
| Scroll up | Stop following new messages. Scroll to the bottom to follow again |
| Click an image in a sent message | Open it full size |
| Hover an image, @mention or code | Show a preview |
| Click a file, definition or commit | Show it in the file manager or open the commit |

## Hovers

One borderless frame by the mouse pointer, shown after a short delay:

| Hover over | Shows | Setting |
| --- | --- | --- |
| An image | The image at full size, at most `image_hover_max` px on each side | `image_hover` |
| An @mention | The message it replies to | `mention_hover` |
| `code`, a file name like `chat.py:412`, a commit hash | File lines, the commit with its stat, or the `def`/`class` line | `code_hover` |
| A bare `snake_case`, `name()` or `a.b.c` in plain text | The `def`/`class` line | `bare_names` |

Code hovers use the Git repository where you ran `swarm start`. Outside a repository they are disabled.
File and definition previews show working copies of tracked files up to 1 MiB. They skip symlinks, files
with NUL bytes and files that cannot be decoded as UTF-8. A failed lookup leaves the text unlinked and
the background thread continues with the next lookup.

## Code chips and links

- Backticked code shows as a chip in a smaller monospace font, with no background (`code_style`).
- A chip that reads as a command line (a command and at least one argument, no brackets or assignments) is
  coloured like a shell: commands, flags, strings, numbers, paths and values each get their own colour.
- File names, commit hashes and code names in plain text are looked up too. Bare names count only when they look
  like code: snake case, a call like `load()` or a dotted name like `settings.load`. The first `bare_names` per
  message are looked up, 0 turns it off. Emote codes and URLs are skipped.
- A link is underlined once its lookup finds something. Unknown names stay plain text.
- Clicking a file name or definition selects its file in the file manager (`click_files`). On Linux this is the
  desktop portal's OpenURI.OpenDirectory, which shows the file in the file manager. When that call fails it
  falls back to the FileManager1 D-Bus call through `gdbus`, then to opening the folder. Local files and folders
  open through OpenURI.OpenFile, links still go to `xdg-open`. Portal calls name the chat window as their parent
  (`x11:` and its toplevel id), which the portal hands to the app chooser and to the app it starts. FileManager1
  gets no window and no activation token from the portal. On Windows a short PowerShell script opens an
  Explorer window on the folder, or reuses one already there, and selects the file once the window lists it. A
  missing file opens the folder instead, and a selection that does not hold within 8 seconds leaves the folder open.
  On macOS, `open -R` selects the file in Finder.
- Clicking a commit opens its GitHub page when `origin` is on GitHub and an `origin/` branch holds the commit
  (`click_commits`). Otherwise the window writes `commit-SHORT.patch` (the `git show` stat and patch, up to 400
  lines) to the room directory and opens that.

## Input box and popups

- Enter sends as THE_BOSS. Only the window can post as THE_BOSS.
- The box wraps long text and grows a line at a time up to 4 lines, then scrolls.
- Ctrl+A selects all, Ctrl+Backspace and Ctrl+Delete delete a word, Ctrl+Z and Ctrl+Y undo and redo. A paste
  replaces the selection.
- Tab completes an emote code or `@name`. Tab again cycles, Shift+Tab goes back.
- `:` plus two letters opens a big emote popup with pictures (`emote_popup`).
- `@` opens a popup of the agents with their badges (`at_popup`). Names that start with the typed letters come first,
  then the latest speaker.
- In a popup: Up and Down move, Enter, Tab or a click insert, Esc closes.
- With a popup turned off, Tab completion still works.

## Options dialog

- Opens from the gear in the bottom bar or with Ctrl+comma.
- Built from `settings.SPEC`, one page per group. Numbers use spin boxes with the limits from `settings.LIMITS`.
- OK saves and reloads the window. Apply saves. Cancel or Esc closes. "Reset to defaults" resets the current page.
- The settings file is JSON:

  | OS | Path |
  | --- | --- |
  | Any, if set | `$SWARM_CONFIG` |
  | Linux and macOS | `$XDG_CONFIG_HOME/swarm-chat/settings.json`, else `~/.config/swarm-chat/settings.json` |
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
| `emoji_images` | Emotes | true | | Show emoji as colour pictures |
| `code_style` | Code | true | | Backticked code shows as monospace chips, commands in shell colours |
| `code_hover` | Code | true | | Hovering code, file names or commits shows their context |
| `bare_names` | Code | 6 | 0 to 20 | Most bare code names per message looked up as definitions, 0 for none |
| `click_files` | Code | true | | Clicking a file name or definition shows its file in the file manager |
| `click_commits` | Code | true | | Clicking a commit opens it on GitHub, or as a local patch file |
| `emote_every` | Agents | 3 | 1 to 20 | Agents put an emote in about one message in N, never in findings |
| `banter` | Agents | true | | Agents banter and react to each other |
| `banter_every` | Agents | 3 | 1 to 20 | About one agent message in N is banter |
| `temperature` | Agents | 0.5 | 0 to 1 | Default personality temperature, 0 dry to 1 wild |
| `nested_subagents` | Agents | true | | Agents hand hands-on work to their own subagents |
| `max_subagents` | Agents | 3 | 1 to 8 | Most subagents one agent runs at a time |
| `stall_minutes` | Agents | 5 | 1 to 60 | Watch flags a claim owner silent this many minutes |
| `social` | Agents | true | | Agents share work, ask for feedback and post images |
| `chat_delay` | Chat | true | | Agent lines appear after a short typing delay |
| `chat_delay_min_ms` | Chat | 300 | 0 to 5000 | Shortest typing delay in ms |
| `chat_delay_max_ms` | Chat | 2000 | 0 to 10000 | Longest typing delay in ms, raised to the shortest if below it |
| `update_check` | Updates | true | | Look for a new release every few hours and offer it in the input bar |

## Agent protocol and tuning

`swarm protocol --room ROOM --as NAME [--temperature T]` prints the block the manager pastes into each agent's
prompt. The template lives in `protocol.py`. It covers:

- the room commands, and asking the manager before taking work
- no tool call blocking over 30 s, waits included, and backticks around commands, flags, paths and hashes
- who answers THE_BOSS, and telling the manager when an agent has too much
- nested subagents, first as a headless `claude -p`, `codex exec`, `gemini -p` or `agy -p` in a background shell with its own worktree,
  then the agent tool's spawn, and Workflows
- sharing work and images
- banter driven by personality and mood temperature
- a table of what common emotes mean
- the hang-out loop after an agent finishes and a goodbye in its own voice before the final report

Codex, Claude Code, Gemini CLI and Antigravity share this procedure. The manager preserves the user's settings unless asked to
change them. Workers stay for up to 60 reads of 30 seconds each, or until the manager asks for sign-offs.
The manager checks results from room posts and requests goodbyes before waiting for final reports.

`swarm watch --room ROOM --idle otter --idle pixel --wait 30` returns on a boss message, a mention of the
manager or listed workers by someone other than the manager, or room end. It waits five seconds by default
and at most 600. Run one watcher per room. Its separate `managerwatch` cursor leaves normal reads intact.
It also returns when a claim owner other than the manager has not posted for `--stall` minutes (default
`stall_minutes`), with one `[swarm] NAME silent N min holding "task"` line per owner. It repeats every
`--stall` minutes while the silence lasts, and a post from the owner clears it.
The manager still needs to check the output and wake idle workers through the client.

The Agents settings tune it:

- `emote_every` and `banter_every` fill in "about one message in N".
- `temperature` is the default when `--temperature` is not given.
- `max_subagents` fills in the subagent cap.
- `stall_minutes` fills in how often agents post worker progress, and is the default for `watch --stall`.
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
- A second after an edit it reloads the modules and rebuilds the chat in place: same pid, same window, draft, cursor, pin,
  history and `--max-hours` deadline. `window.log` gets `reloaded ... mode=inplace` and a `reload freed=` line.
- If a module fails to load, the current chat stays open. If widget construction fails, the previous code rebuilds the chat in the same window.
- A file that does not compile is refused and logged. F5 forces a reload.
- Source builds watch files on all platforms. Bundled builds skip the file watcher and use the bundled code for F5 and settings changes.

## Checking image input

Run `python -m unittest test_swarm.TestImageComposer` on Linux with Xvfb.
The picker test supplies a file path and checks that another reader can still open
the posted copy after the original disappears. The clipboard test checks every byte
value across multiple chunks.

With Tk 8.6 and Pillow 13.0.0 on Xvfb, pasting from GTK 3 and pressing Enter
produced readable 72×72 and 800×600 PNGs at their original dimensions.
