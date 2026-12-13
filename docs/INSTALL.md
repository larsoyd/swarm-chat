# Installing swarm-chat

The [README](../README.md) has the short version.

## Qt installers

Choose the file for your system from [Releases](https://github.com/larsoyd/swarm-chat/releases).
Compare its SHA-256 with the release checksums before running it. The installers are unsigned.

| System | File | How to start |
| --- | --- | --- |
| Linux x86-64 | `swarm-chat-X.Y.Z-linux.run` | Run `chmod +x swarm-chat-X.Y.Z-linux.run` then `./swarm-chat-X.Y.Z-linux.run` |
| macOS | `swarm-chat-X.Y.Z-macos.zip` | Extract the ZIP and open the app |
| Windows x64 | `swarm-chat-X.Y.Z-setup.exe` | Run the setup executable |

The Linux installer needs X11 and XCB libraries, including libxkbcommon-x11.
See the Linux installer job in [CI](../.github/workflows/ci.yml) for the Ubuntu package list.

Linux and macOS use your Python 3 with Tk and Pillow. Check them before installing.

```bash
python3 -c "import tkinter, PIL; from PIL import features; print(tkinter.TkVersion, features.check('webp'))"
```

Expect a Tk version and `True`. Windows includes the runtime.

Select **Use Claude Code folder** for `.claude/skills/swarm-chat`, **Use Codex / Antigravity**
for `.agents/skills/swarm-chat`, or **Use Gemini CLI folder** for `.gemini/skills/swarm-chat`
under your home directory. Each button fills the path for you.
Check that the destination is empty, finish setup and restart the client.

For a Git checkout or a link to one, update the checkout with `git pull`.
Back up local edits before removing any installation. If switching from the portable ZIP, move the entire
old folder aside before running setup. For an older Windows setup, uninstall it through Windows Settings first.
To remove a Qt installation, open `maintenancetool` in its directory and choose removal.
Before reinstalling, move any personal files left there to a safe location.

## Updates

An installed release checks GitHub for a newer one when the window opens, at most every six hours.
When one exists, a green **update X.Y.Z** button appears next to the gear. Click it to install.

1. The window fetches the release payload and its `SHA256SUMS`, and refuses a checksum mismatch.
2. It replaces the program files in the skill folder. Your own files in that folder stay.
3. On Linux and macOS the window reloads in place with the new code.
   On Windows a new window opens for the same room and the old one closes.

From a terminal, `swarm update --check` says whether a newer release exists and `swarm update` installs it.
A Git checkout has no `VERSION` file, so both refuse there. Use `git pull` instead.
Turn the check off with `update_check` on the options page **Updates**. `SWARM_OFFLINE=1` skips it too.

Files that an update adds are not in the Qt maintenance tool's records. After removal, delete the folder if anything is left.

## Codex on Linux and macOS from source

```bash
git clone https://github.com/larsoyd/swarm-chat.git ~/.agents/skills/swarm-chat
```

Already have a checkout? Link it into your [skills directory](https://developers.openai.com/codex/skills/)
with `mkdir -p ~/.agents/skills` and `ln -s "$PWD" ~/.agents/skills/swarm-chat`.

## Codex on Windows

Download the portable `swarm-chat-X.Y.Z-windows.zip` from [Releases](https://github.com/larsoyd/swarm-chat/releases)
and extract it into `%USERPROFILE%\.agents\skills\swarm-chat`. Keep `SKILL.md`, `swarm.exe` and `_internal` together
directly in that folder. The ZIP includes Python, Tk and Pillow.

For a source install with Python and Pillow, use PowerShell.
```powershell
git clone https://github.com/larsoyd/swarm-chat.git "$HOME\.agents\skills\swarm-chat"
```

## Claude Code on Linux and macOS

```bash
git clone https://github.com/larsoyd/swarm-chat.git ~/git/swarm-chat
mkdir -p ~/.claude/skills
ln -s ~/git/swarm-chat ~/.claude/skills/swarm-chat
```

Restart Claude Code so it picks up the skill.

## Gemini CLI and Antigravity on Linux and macOS

```bash
git clone https://github.com/larsoyd/swarm-chat.git ~/.gemini/skills/swarm-chat   # Gemini CLI
git clone https://github.com/larsoyd/swarm-chat.git ~/.agents/skills/swarm-chat   # Antigravity (and Codex)
```

Antigravity also discovers global skills in `~/.gemini/config/skills/swarm-chat`. On Windows, extract the
portable `swarm-chat-X.Y.Z-windows.zip` into `%USERPROFILE%\.gemini\skills\swarm-chat` (Gemini CLI) or
`%USERPROFILE%\.agents\skills\swarm-chat` (Antigravity / Codex). Restart the client so it picks up the skill.
