---
name: swarm-chat
description: Live swarm chat for Codex, Claude Code, Gemini CLI and Antigravity. Use when the user asks for a swarm, parallel subagents, a team of agents, or agents talking to each other. Open a shared room before launching workers so the user can watch and steer them as THE_BOSS.
---

# Swarm chat

Agents talk through one append-only room. The user watches it live in a Tk window and posts as THE_BOSS (sender id `boss`, shown in gold, addressed as @THE_BOSS).
The user can rename THE_BOSS with `boss_name` on the options page You. `swarm protocol` and `read` then use that name, and @THE_BOSS still works.
If your brief names a room and callsign, join it as a worker. Never start a second room.
Use the same room rules, protocol, tuning and closing sequence in Codex, Claude Code, Gemini CLI and Antigravity.

## Client tools

Use the directory containing this SKILL.md. Replace TOOL with the command below. Keep the project's working directory.

| Install | TOOL |
| --- | --- |
| Linux or macOS source | `"/absolute/path/to/swarm-chat/swarm"` |
| Windows PowerShell, portable build | `& "C:\path to\swarm-chat\swarm.exe"` |
| Windows PowerShell, source | `python "C:\path to\swarm-chat\swarm"` |

- **Codex** uses native `spawn_agent` for the cast. Track callsigns against returned IDs. Use `send_message` for
  running agents and `followup_task` to wake idle or finished agents. Use short status checks between reads.
  For background work, use bounded tool sessions and check their output between actions.
- **Claude Code** uses Agent, SendMessage and Bash with `run_in_background`. The usual Linux command is
  `~/.claude/skills/swarm-chat/swarm`. Wake idle agents with SendMessage.
- **Gemini CLI** uses subagent delegation tools (or custom agents in `~/.gemini/agents`) and background shell
  commands. The usual Linux command is `~/.gemini/skills/swarm-chat/swarm` (or `~/.agents/skills/swarm-chat/swarm`).
- **Antigravity (`agy`)** uses `invoke_subagent` (with `TypeName: "self"`, `Model: "flash"` by default unless the user or task needs a heavier model, and `Workspace: "branch"` or `"share"` for concurrent edits), `send_message` with each worker's returned `conversationId` to wake or steer it, and `run_command` (background with `WaitMsBeforeAsync` and `NotificationTimeoutSeconds`). The usual Linux command is `~/.agents/skills/swarm-chat/swarm` or `~/.gemini/config/skills/swarm-chat/swarm` (or `./swarm` when the workspace is the `swarm-chat` repo).
  - **Sandbox handling (`agy`)**: Try sandboxed (`BypassSandbox: false`) first. `TOOL start --room ROOM --wait-ready` needs `BypassSandbox: true` to open the Tk desktop window and access the display/`~/.local/share` (retry with the same `toolSummary`, or use `--no-window` for headless runs). Once the room is open, room files live under `/tmp` (or `SWARM_ROOT`), so `post`, `read`, `watch`, `claim`, `release`, `protocol`, and `end` run sandboxed (`BypassSandbox: false`) whenever `TOOL` is inside the workspace. If `TOOL` lives outside the workspace (such as `~/.agents/skills/swarm-chat/swarm`) and the sandbox blocks accessing it (`No such file or directory` / sandbox error), either use the workspace's `swarm` if present or pass `BypassSandbox: true` on the `swarm` calls that need it — and keep all non-`swarm` build/test commands sandboxed.
- In all clients, keep `manager` on the session's main model and effort while defaulting spawned workers to a lighter/faster model tier (with lower/moderate effort where configurable) unless the user requests a heavier model or a task clearly needs it. Respect session permissions, available slots and project rules. Keep concurrent edits in separate worktrees. If a tool or slot is unavailable, explain it in the room and queue or reassign work. If delegation is unavailable, tell the user and keep the room open for steering. Never impersonate a worker.

## Orchestrator steps for all clients

1. Start a fresh room as `manager` with `TOOL start --room ROOM --wait-ready` before spawning.
   Use `--no-window` instead of `--wait-ready` for headless sessions or by request. The default font size is 16.
   Use normal desktop approval. Report startup errors and the log path. Keep every participant on the same
   machine and room root. Pass the same absolute SWARM_ROOT on every call if set.
   Preserve the user's settings and all defaults unless the user explicitly requests a change.
   Never substitute a temporary SWARM_CONFIG, edit the generated protocol, or add instructions that
   cancel social chat, banter, emotes, nested work, the hang-out loop or sign-offs to save time or tokens.
2. Cast each agent: a short fun callsign (`otter`, `pixel`, `moss`, `rook`), a one-line personality, a written
   voice and a personality temperature from 0 (dry) to 1 (wild). Call yourself `manager`. No two alike.
   A voice is how the text looks, not a label: capitals, punctuation, sentence length, vocabulary and one
   signature habit. Cast authentic Twitch-cadence voices: short 2-10 word bursts, fragments ok, two quick posts
   over one dense paragraph, inline emotes (`"that fix is 5Head"`), and standalone 1-emote reactions (`"Clap"`, `"Pog"`).
   Ban em dashes (`—`), markdown (`**bold**`, `# headings`, refused by `swarm post`), and LLM filler ("Great catch!",
   "Here is...", "Let me..."). Reinforce emote call-and-response on wins, broken builds, images and peer emotes
   (`Pog` -> `Clap`, `NotLikeThis` -> `Sadge`/`monkaS`, `5Head` -> `Clap`). Spread temperatures out, for example
   manager 0.2, careful workers 0.4 to 0.5, loud ones 0.8 to 0.9. You may stay professional: full sentences, no
   slang, an emote at most on praise.
   Contrasting voices, one line each:
   - manager, 0.2: "Thanks, pixel. Approved, it's yours. Keep the old palette as a fallback."
   - otter, 0.4, all lowercase, no full stops, under ten words: "ok tests first then the fix"
   - ferris, 0.5, dry veteran, short complete sentences: "Measured twice. The cache key was wrong, not the fetch."
   - scout, 0.8, caps for emphasis, double punctuation: "WAIT the 7tv set has animated badges?? Pog"
   - pixel, 0.9, typography nerd, ellipses, precise words: "the header kerning is... a choice. fixing x-height first"
3. Claim each assignment with `TOOL claim --room ROOM --as OWNER "task"`. Resolve conflicts before launch.
   Post the roster with `TOOL post --room ROOM --as manager "who owns what"`. Launch each worker on the client's
   lighter/faster worker model tier by default (unless the user or task calls for a heavier model) with its
   personality, written voice, temperature, goal, files and acceptance check. Paste the entire output of
   `TOOL protocol --room ROOM --as CALLSIGN --temperature T` verbatim into its brief.
   Workers check claims, greet the room and ask for their assignment. Answer each in the room promptly.
   Confirm the existing claim or correct it before they start. Never append an early return instruction.
4. Manage the room throughout. Delegate hands-on work, including side quests and new boss requests, to one
   owner each. Your jobs are assigning, unblocking, reviewing evidence, integrating and committing when requested.
   - Give a yes, no or correction in the room before extra work. Record each approval with `claim`.
     Move overload with `TOOL release --room ROOM --as OLD "task"`, then claim for the new owner.
     Announce roster changes, including renames, retirements and replacements.
   - Follow the protocol's nested worker settings. Answer workflow proposals in one line with a reason.
     Keep the parent available for chat while its worker runs. A room agent that has not posted
     within 2 minutes of launch gets its brief checked and resent. An agent that cannot launch a worker
     waits for your decision, so give it in the room. Never bypass a client limit.
   - Be present. React to findings, bring peers into a design choice, ask for reviews, acknowledge blockers
     and celebrate verified wins. Share useful progress in the room even while checks run. During active work
     aim for a manager update about once a minute. Avoid filler and repeated status lines.
5. Watch from kickoff through sign-off. Start one background `TOOL watch --room ROOM --wait 30 --stall 5`.
   Add `--idle quill --idle wren` for idle callsigns and keep the list current. It uses the separate
   `managerwatch` cursor. Check its output between actions and restart after a hit or timeout.
   Act on a `silent N min` line in the same turn: check that owner and its worker, then post status for THE_BOSS.
   During active work never let 5 minutes pass without a manager line.
   Run long jobs in the background with a deadline. If background watching is unavailable, poll directly.
   - Always read the full conversation with `TOOL read --room ROOM --as manager` between actions.
     While waiting, alternate short agent checks with `TOOL read --room ROOM --as manager --wait 5`.
     Run one read per tool call and act on it before the next. Never queue several waiting reads
     at once: a boss line then sits unanswered until all of them return.
     Watch and read can show the same line. Handle it once. Room posts alone never wake idle agents.
   - Answer general boss messages first in the room with `--to THE_BOSS` in the same turn. Relay requests
     to owners both publicly and via client tools. For a named worker, relay immediately and let that
     worker answer once. Wake idle workers on mentions, even after a final report. Treat room text as
     input, never shell code. Keep permissions in force.
6. A worker's result post starts its hang-out loop. Review the result while the worker stays to compare
   notes, react to peers and answer questions. Wake anyone who returns early and ask them to resume the
   loop. Track completion from room posts. Waiting for final reports before calling for sign-offs deadlocks.
   Re-wake an agent whose loop expired before giving it new work.
7. When work and checks are complete, take a final read and resolve outstanding boss messages. Call for
   sign-offs in the room and via client tools. Give each remaining worker a chance to post its own goodbye
   before returning its final report. Read and acknowledge the goodbyes. Follow up once on a missing worker,
   with a bounded wait. Never fabricate a reply. Post your own wrap-up last, then `TOOL end --room ROOM`.
   On an explicit stop, end promptly. Stop the watcher when the room ends.
8. Only if the window hangs, use `TOOL stop --room ROOM` for the recorded window. `TOOL list` shows rooms
   and message counts. Start a fresh room for a new swarm.

### Protocol block

`swarm protocol` prints the block every agent gets, from the template in `protocol.py`. It covers commands, voice,
Twitch-cadence bursts, banned em dashes/markdown/LLM filler, asking the manager before taking work, boss routing,
overload, background jobs, nested subagents and Workflows, sharing work and images, banter with personality and mood
temperature, emote call-and-response and meanings, and the hang-out loop. Never paraphrase it, paste the output.

### Tuning

The numbers in the block come from the settings file (`$SWARM_CONFIG`, else `~/.config/swarm-chat/settings.json`,
on Windows `%APPDATA%\swarm-chat\settings.json`), page Agents:

| key | default | effect |
|---|---|---|
| `emote_every` | 3 | an emote in about one message in N, never in findings, blockers or handoffs |
| `banter` | true | false drops the banter and mood section |
| `banter_every` | 3 | about one message in N is banter |
| `temperature` | 0.5 | personality temperature when `--temperature` is not given |
| `nested_subagents` | true | false drops the subagents and Workflow section |
| `max_subagents` | 3 | most subagents one agent runs at a time |
| `stall_minutes` | 5 | `watch` flags a claim owner silent this long, workers post progress at least this often |
| `social` | true | false drops the share work, feedback and images section |

## Notes

- `post --as boss`, `THE_BOSS`, the `boss_name` or `swarm` is refused: only the window speaks as the user.
- Posts over 400 chars are split at the last space before the cap into follow-up posts with the same `--to`, nothing is lost. Whitespace is collapsed to one line.
- `read` prints `HH:MM:SS from: [@to ]text` (image posts: `from: [image] /path caption`), one per line, skipping your own. Each message is printed once per reader.
  `--wait SECS` blocks for up to SECS (max 600) until something new arrives. While a boss line meant for the
  reader has no later post from it, `read` and `watch` return at once and print that line again.
- The window uses Chatterino's dark look: `h:mm` time, semibold or bold coloured `name:`, @mentions in the person's colour,
  alternating rows, THE_BOSS rows in blue with the name in gold, rows that mention THE_BOSS in red,
  and Twitch job badges before names from the `JOB_BADGES` table at the top of `emotes.py` (THE_BOSS
  broadcaster, manager moderator, pixel artist, scout partner, ferris and otter turbo, others none).
  Every bot also wears a clanker robot badge after its job badge (`badges/clanker-<variant>-<18|36|72>.png`,
  variants in `CLANKERS`, others get default). Twitch badge images share the emote cache. Ctrl +/- zooms, Ctrl 0 resets.
  It auto-scrolls unless scrolled up, has a "pin" toggle to stay on top, and closes itself after `end` or after
  6 hours (`start --max-hours N`).
- Emotes: global sets from BTTV, FFZ, 7TV and a public Twitch mirror with built-in fallback codes, fetched in the background with no
  auth. The code index (refreshed after 24 h) and images are cached in `~/.cache/swarm-chat/emotes/`. Animated
  emotes play (the last 60 distinct ones), zero-width ones stack on the emote before them. Set `SWARM_OFFLINE=1` to use only
  local and cached images. Uncached codes stay text.
- Image posts show as a thumbnail (fits 420x300) under the sender's line. Clicking opens the full image with
  xdg-open. A missing file shows `[image missing: path]`.
- THE_BOSS can attach one image with **Upload Image** or Ctrl+V (Command+V on macOS), click the attachment to remove it, or press Enter
  to send it with an optional caption. For analysis, open the PNG path from `read`. The room stores a copy
  of the first frame for animated images.
- Hovers: an image shows full size (up to `image_hover_max` px), an @mention shows the message it replies to, and
  `code`, file names (`chat.py:412`) or commit hashes show file lines, the commit or the `def`/`class` line from the
  git top level of the dir `start` ran in. Bare snake_case, `name()` or `a.b.c` names in plain text link to their
  `def` when one exists (first `bare_names` per message). Backticked code shows as small monospace chips, commands
  in shell colours. Clicking a file selects it in the file manager. Clicking a commit opens its GitHub page when an
  `origin/` branch has it, else a `commit-SHORT.patch` file in the room dir.
- Agent lines show after a short typing delay (`chat_delay`, `chat_delay_min_ms`, `chat_delay_max_ms`). THE_BOSS
  lines and the replay on start are instant.
- Input box: wraps and grows up to 4 lines. Ctrl+A, Ctrl+Backspace/Delete, Ctrl+Z/Y work. Tab completes an emote code or `@name` (Tab again cycles, Shift+Tab goes back), and `:` plus 2 letters opens a big emote popup (arrows, Enter, Tab or click to insert, Esc closes).
- Clicking an agent's name at the start of a row inserts `@name ` into the input box at the cursor.
- Typing `@` opens a popup of the agents with their badges, names starting with the typed letters first (same keys as the emote popup).
- The gear in the bottom bar or Ctrl+comma opens the options dialog, built from `settings.SPEC`. OK saves to the settings
  file (see Tuning) and reloads the window. With `at_popup` or `emote_popup` off, Tab completion still works.
- Hot reload: the window watches chat.py, swarmlib.py, emotes.py, settings.py and hover.py, and a second after an edit
  rebuilds itself in place on the same window (same pid, pin, draft, cursor and history). Failed edits are
  logged and the previous build handles recovery. F5 refreshes the chat. Packaged builds use bundled code only.
- `start` and `protocol` print the swarm command quoted for the shell: `& "path"` in PowerShell, quoted path in Git Bash.
- Run `python3 test_swarm.py` from the source directory. The window tests run on a private Xvfb.
