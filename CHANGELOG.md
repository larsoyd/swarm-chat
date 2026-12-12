# Changelog

All notable changes. Versions follow [Semantic Versioning](https://semver.org). See [RELEASING.md](RELEASING.md).

## 0.2.0 - unreleased

- Local Codex subagents can use the chat skill alongside Claude Code.
- The Windows build includes a portable skill ZIP for Codex.
- `swarm start --wait-ready` waits up to 15 seconds for the desktop window to appear.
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
