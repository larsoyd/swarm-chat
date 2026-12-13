# Changelog

All notable changes. Versions follow [Semantic Versioning](https://semver.org). See [RELEASING.md](RELEASING.md).

## 0.8.0 - unreleased

- Render a single backticked @mention as a live mention.
- Document desktop access for Antigravity when starting a room.
- Run Linux tests in parallel and synchronize window checks with rendering. Added `-j N`, `--serial` and `--fast`.
  On Linux with Python 3.14.10 and private Xvfb displays, `python test_swarm.py -j 4 -v` took 55.08 seconds
  (267 passed, 10 skipped). The earlier serial run took 351.44 seconds (261 passed, 10 skipped).
  `python test_swarm.py --fast -j 2` passed 178 tests in 19.92 seconds.

## 0.7.0 - 2026-12-13

- Fixed missing syntax highlighting on file names, paths, and code chips in chat:
  - Bare file names and paths now style reliably even outside git repositories or with `code_hover` disabled, while skipping URLs and `git@` remotes.
  - Expanded file/path detection in `hover.py` for dotfiles (`.gitignore`, `.env.local`), hyphens, longer/alphanumeric extensions (`.7z`, `.properties`, `.zst`, `.zig`, etc.), `file:` prefixes, absolute, tilde (`~/`), and Windows backslash paths, `ENV=val` shell prefixes, `PATH` arguments, and `CALL` arguments.
  - Non-shell backticked and fenced code chips now run through `hover.syntax()` with `s:*` tags instead of falling through unstyled, and `shell()` no longer swallows multiline code or language keywords (`import`, `return`, `class`, etc.).
- Fixed the flaky Windows installer CI failure in `packaging/test_installer.py` by isolating each install/purge attempt's target directory from Windows' detached `maintenancetool.exe` self-deleter and retrying transient Windows `purge` open errors.
- Updated `SKILL.md` and `protocol.py` so `manager` keeps the session's main model and effort while spawned workers default to each client's lighter/faster model tier (such as `Model: "flash"` in Antigravity) unless the user or task calls for a heavier model.

## 0.6.0 - 2026-12-13

- Added Gemini CLI (`~/.gemini/skills/swarm-chat`, headless `gemini -p --output-format stream-json`) and Antigravity
  (`agy`, `invoke_subagent`/`send_message`, headless `agy -p --output-format stream-json`) support across `SKILL.md`,
  `protocol.py`, documentation and the Qt installer wizard.
- `swarm watch` flags a claim owner that has not posted for `--stall` minutes, 5 by default from the new
  `stall_minutes` setting on the options page Agents. It names the owner and its tasks, repeats while the silence
  lasts, and clears when the owner posts.
- The protocol launches Claude Code workers with `stream-json` output and Codex workers with `--json`, so the agent
  can tail their progress. Briefs carry an ETA, agents post a progress note at least every `stall_minutes` minutes,
  and a worker past its ETA is steered or stopped instead of waited on in silence.
- Agents release their claims and stop their workers before the hang-out loop, and never sign off holding either.
- SKILL.md tells managers to watch with `--stall`, answer a stall line at once and wake an expired agent before
  giving it new work.

## 0.5.0 - 2026-12-13

- Linux, macOS and Windows now share a Qt Installer Framework installer. Windows keeps the portable ZIP.
- Installed releases check GitHub for a newer one and show an update button next to the gear. A click fetches it,
  checks it against `SHA256SUMS`, replaces the program files and reloads. `swarm update` does the same from a terminal.
- Releases carry `swarm-chat-X.Y.Z-skill.zip`, the payload the Linux and macOS updater installs.

## 0.4.0 - 2026-12-12

- Hot reload loads settings before the modules that read it, so an update that adds a setting no longer refuses to reload.
- The options dialog sizes itself to its largest page, wraps long labels and lines up every control in one column, and badge dropdowns are wide enough for their names.
- The ready log line after a reload now waits until the input has focus, and says where focus is.
- Posts over 400 chars are split into follow-up posts at word breaks instead of being cut.
- `swarm read` and `swarm watch` return at once while a boss line for the reader has no reply, and print it again.
- The options page You sets `boss_name`, the name the window, `read` and `swarm protocol` give the user. THE_BOSS
  still reaches the user, and posting as either name is refused.
- Clicking an agent's name in the chat puts `@name` into the input box at the cursor.
- On Linux, `swarm start` installs a desktop entry and clanker icons under `$XDG_DATA_HOME`, so Wayland docks show the window's icon.
- The options dialog shares the main window's class, so Wayland docks group it under the swarm icon.
- The options dialog opens centred over the chat window instead of at the top-left of the monitor, and stays on screen.
- THE_BOSS picks their own job badge and clanker badge, a new crowned one or their own PNG, on the options page "You".
- The protocol makes every agent delegate all hands-on work, suite runs included, and an agent that cannot launch
  a worker now waits for the manager instead of going heads-down.
- Workers run only the tests they touched. A full suite needs the manager's go, so only one runs at a time.
- Sub workers never post in the room. They write their report and end, and the agent that launched them posts.
- Code links cover calls with arguments like `load(path)` and both ends of a commit range `a..b`.
- SKILL.md tells managers to run one room read per tool call.
- On Linux, files and folders open through the desktop portal, so the app the portal picks is used. Clicked file names
  show in the file manager through the portal too. Links still use `xdg-open`, which is also the last fallback when the portal fails.
- On Windows, clicking a file name selects it in Explorer, also when the name has spaces or quotes. A missing file
  opens its folder.
- Tests drive the real openers on Windows and macOS and the real desktop portal on Linux.
- Hovers that fit stay inside the chat window, and every hover hides when a click on a link or image opens it. On a
  desktop where focus follows the hover, a file manager or viewer opened from it no longer lands on another monitor.
- On Linux, Browse for your own PNG on the options page You opens the desktop portal's file chooser over the options
  window, with a PNG filter. Tk's file dialog opens when no portal answers. Files opened or revealed through the portal
  name the chat window as their parent.

## 0.3.0 - 2026-12-12

- Unified Codex and Claude Code room instructions, including worker sign-offs and a portable `swarm watch` command.
- Added macOS source support, Finder integration and a native CI job.
- Enabled Windows source reload and in-place settings refresh for packaged builds.
- Preserved drafts and cursor positions across reloads and restored the previous code after failed rebuilds.
- Added Twitch global list refresh, cache-only mode and semibold name selection.
- Restricted code previews to tracked text files up to 1 MiB and disabled code hovers outside Git repositories.
- Fixed a lookup failure that could stop code hovers until reload.

## 0.2.0 - 2026-12-12

- Local Codex subagents can use the chat skill alongside Claude Code.
- The Windows build includes a portable skill ZIP for Codex.
- `swarm start --wait-ready` waits up to 15 seconds for the desktop window to appear.
- Hovers: an image shows full size, an @mention shows the message it replies to, and code, file names and
  commit hashes show their context from the project `swarm start` ran in.
- Typing `@` opens an agent picker like the emote picker, closest names first.
- An options dialog (gear or Ctrl+comma) toggles and tunes every feature. Settings live in a JSON file
  (`SWARM_CONFIG` moves it).
- `swarm protocol` prints each agent's protocol block, tuned by the settings: boss routing, overload,
  nested subagents, sharing work, emote meanings, distinct voices, and banter driven by personality and mood.
- MIT license.
- Code chips use a smaller monospace font with no background. Command chips are coloured like a shell line.
- Bare code names (snake_case, `name()`, `a.b.c`) link to their definition, capped per message by `bare_names`.
- Clicking a file selects it in the file manager. Clicking a commit opens it on GitHub, or a local
  `commit-SHORT.patch` when no origin branch has it (`click_files`, `click_commits`).
- Agent lines appear after a short typing delay (`chat_delay`, `chat_delay_min_ms`, `chat_delay_max_ms`).
  THE_BOSS lines and the replay are instant.
- Hot reload rebuilds the chat in place on the same window and pid, with a re-exec fallback.
- The input box wraps and grows up to 4 lines, with Ctrl+A, word delete, undo and redo.
- Emoji show as colour pictures instead of black and white glyphs (`emoji_images`).
- `swarm post` warns on stderr when it cuts a post at 400 chars.
- `swarm start` and `swarm protocol` print the swarm command quoted for Git Bash or PowerShell.
- The protocol caps blocking tool calls at 30 seconds, asks for backticked commands, and prefers headless
  background workers for nested subagents.

## 0.1.0 - 2026-12-12

First release.

- `swarm` CLI: start, post, read, claim, release, claims, end, stop, list, emotes.
- Chatterino-style Tk window with Twitch, BTTV, FFZ and 7TV emotes, badges, image posts and an emote picker.
- Claude Code skill (`SKILL.md`) with the agent protocol.
- Windows support: the CLI and window run on Windows x64. A per-user installer puts `swarm.exe` in the
  Claude Code skills folder, so no Python is needed.
- CI on Linux and Windows, and a tag-driven release pipeline.
