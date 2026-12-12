# Installing swarm-chat

The [README](../README.md) has the short version.

## Codex on Linux and macOS

```bash
git clone https://github.com/larsoyd/swarm-chat.git ~/.agents/skills/swarm-chat
```

Already have a checkout? Link it into your [skills directory](https://developers.openai.com/codex/skills/)
with `mkdir -p ~/.agents/skills` and `ln -s "$PWD" ~/.agents/skills/swarm-chat`.

## Codex on Windows

From the latest [CI run on main](https://github.com/larsoyd/swarm-chat/actions/workflows/ci.yml?query=branch%3Amain),
download and unpack the **windows-installer** artifact. Extract the inner `swarm-chat-X.Y.Z-windows.zip`
into `%USERPROFILE%\.agents\skills\swarm-chat`. Keep `SKILL.md`, `swarm.exe` and `_internal` together
directly in that folder. The ZIP includes Python, Tk and Pillow.

For a source install with Python and Pillow, use PowerShell.
```powershell
git clone https://github.com/larsoyd/swarm-chat.git "$HOME\.agents\skills\swarm-chat"
```

## Claude Code on Windows

1. Download `swarm-chat-X.Y.Z-setup.exe` from [Releases](https://github.com/larsoyd/swarm-chat/releases).
2. Run it. It installs for your user only, into `%USERPROFILE%\.claude\skills\swarm-chat`. No admin rights, no Python.
3. The installer is unsigned, so SmartScreen warns once. Click **More info**, then **Run anyway**.
   It also warns if it cannot find Claude Code, with a link to install it.
4. Restart Claude Code.

Uninstall from **Settings > Apps**. Already have a git checkout there? The installer refuses, so use `git pull`.

## Claude Code on Linux and macOS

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
