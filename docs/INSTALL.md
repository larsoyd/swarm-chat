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

Select **Use Codex folder** for `.agents/skills/swarm-chat` or **Use Claude Code folder**
for `.claude/skills/swarm-chat` under your home directory. Both buttons fill the path for you.
Check that the destination is empty, finish setup and restart the client.

For a Git checkout or a link to one, update the checkout with `git pull`.
Back up local edits before removing any installation. If switching from the portable ZIP, move the entire
old folder aside before running setup. For an older Windows setup, uninstall it through Windows Settings first.
To remove a Qt installation, open `maintenancetool` in its directory and choose removal.
Before reinstalling, move any personal files left there to a safe location.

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
