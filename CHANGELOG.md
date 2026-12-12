# Changelog

All notable changes. Versions follow [Semantic Versioning](https://semver.org). See [RELEASING.md](RELEASING.md).

## 0.2.0 - unreleased

- Local Codex subagents can use the chat skill alongside Claude Code.
- The Windows build includes a portable skill ZIP for Codex.
- `swarm start --wait-ready` waits up to 15 seconds for the desktop window to appear.

## 0.1.0 - 2026-12-12

First release.

- `swarm` CLI: start, post, read, claim, release, claims, end, stop, list, emotes.
- Chatterino-style Tk window with Twitch, BTTV, FFZ and 7TV emotes, badges, image posts and an emote picker.
- Claude Code skill (`SKILL.md`) with the agent protocol.
- Windows support: the CLI and window run on Windows x64. A per-user installer puts `swarm.exe` in the
  Claude Code skills folder, so no Python is needed.
- CI on Linux and Windows, and a tag-driven release pipeline.
