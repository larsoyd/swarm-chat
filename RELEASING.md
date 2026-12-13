# Releasing

## Versions

swarm-chat follows [Semantic Versioning](https://semver.org): `MAJOR.MINOR.PATCH`.

| Bump | When |
| --- | --- |
| MAJOR | A CLI command or flag is removed or renamed, the room file format changes, or the agent protocol in `SKILL.md` changes in a way old agents break on |
| MINOR | New commands, flags, window features or emotes, in a backward-compatible way |
| PATCH | Bug fixes only |

Before 1.0.0, a MINOR bump may also break things. The changelog says so when it does.

## Support

| Platform | Status | Tested by |
| --- | --- | --- |
| Linux, X11 or XWayland | Supported | CI on `ubuntu-latest`, full suite on a private Xvfb and installer smoke test |
| Windows x64 | Supported | CI on `windows-latest` (Windows Server 2025): suite from source, suite against the frozen exe, silent install and uninstall |
| macOS | Supported | CI on `macos-latest` with native Tk, including installer smoke test, excluding X11 tests |

Python 3.14 is what CI runs. Source installs need Python 3 with Tk and Pillow. The Windows installer
bundles its own Python, Tk and Pillow.

## Branches

`main` always matches the latest release tag. Work for the next version happens on `next`, and
`main` only moves when a release is cut.

## Cutting a release

1. Merge `next` into `main` and make sure CI is green on `main`.
2. In `CHANGELOG.md`, rename the `## X.Y.Z - unreleased` heading to `## X.Y.Z - YYYY-MM-DD`. Commit.
3. Tag and push:

   ```bash
   git tag -a vX.Y.Z -m vX.Y.Z
   git push origin main vX.Y.Z
   ```

4. The `release` workflow runs the full CI, then publishes a GitHub Release with the notes from that
   changelog section. It refuses to publish when the section is missing.
5. Start a new `## X.Y.Z - unreleased` section for the next version.

A failed release run publishes nothing. Fix the cause, delete the tag (`git push origin :vX.Y.Z`), and tag again.

## Artifacts

| File | What |
| --- | --- |
| `swarm-chat-X.Y.Z-linux.run` | Linux x86-64 offline installer |
| `swarm-chat-X.Y.Z-macos.zip` | macOS offline installer app |
| `swarm-chat-X.Y.Z-setup.exe` | Windows installer. Per-user, no admin rights. Installs into `%USERPROFILE%\.claude\skills\swarm-chat` |
| `swarm-chat-X.Y.Z-windows.zip` | Portable Windows skill with the executable and its runtime for Codex, Gemini CLI and Antigravity, also the Windows update payload |
| `swarm-chat-X.Y.Z-skill.zip` | Linux and macOS skill files, the update payload for those systems |
| `swarm-chat-X.Y.Z.tar.gz` | Source tarball made with `git archive` from the tag |
| `SHA256SUMS` | SHA-256 of each file |

Check a download:

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

```powershell
Get-FileHash swarm-chat-X.Y.Z-setup.exe -Algorithm SHA256
```

## Building installers

Build on each target OS using Qt Installer Framework 4.11.1. Keep `binarycreator` next to
its matching `installerbase`. On Windows install PyInstaller and Pillow as pinned in CI.

```sh
python packaging/build.py --version 0.0.0 --binarycreator /path/to/binarycreator
```

On Linux, run `python packaging/test_installer.py dist/swarm-chat-0.0.0-linux.run`
in a disposable test environment. The native jobs use the same test with each platform's artifact.
With IFW 4.11.1 and Python 3.14.10, two Linux install and removal cycles passed.
Changing `RemoveTargetDir` to true made the user-file preservation check fail.
The Linux wizard on Xvfb also warned on an existing checkout and preserved its permissions.

The output goes to `dist`. For macOS, archive the app with `ditto` as in CI to retain executable modes.
The installers are unsigned. On Windows, SmartScreen may warn on first launch.

When changing framework versions, check each platform's `Updates.xml` under
[Qt's SDK repository](https://download.qt.io/online/qtsdkrepository/), verify the corresponding
archives and update the paths and SHA-256 hashes together. Run the native jobs before tagging.

## Testing Windows locally

Pass a built Windows installer as the optional third argument to test the installed executable
and remove it in a private Wine prefix. Use a fresh work directory.

```bash
packaging/windows/test-under-wine.sh /path/to/workdir /path/to/python-3.14.x-amd64.exe /path/to/swarm-chat-0.0.0-setup.exe
```

Wine is a smoke test. The `windows-latest` CI job is the native check.

### Code hover regression checks

Python 3.14.10 and Git 2.56.1 passed all 31 checks below. The v0.2.0 lookup code failed the new
private path, non-repository, binary, size and worker recovery cases.

```sh
timeout 40 python -m unittest test_swarm.TestHover test_swarm.TestCli.test_start_records_project_dir
```

The two window checks also passed on private Xvfb displays outside the sandbox.

```sh
ulimit -c 0 || exit 1
timeout 90 env -u DISPLAY -u WAYLAND_DISPLAY PULSE_SERVER=unix:/nonexistent/swarm KDE_DEBUG=1 \
  python -m unittest -f test_swarm.TestWindow.test_code_style_and_hover \
  test_swarm.TestWindow.test_click_shows_files_and_opens_commits
```

## Reload and offline checks

Run these from a source checkout on Linux with Xvfb and xdotool installed.

```sh
python3 test_swarm.py TestWindow.test_reload_recovers_failed_build_with_draft TestWindow.test_bundled_refresh_ignores_adjacent_source TestEmotes.test_offline_uses_stale_index_and_cached_images_only
```

Python 3.14.10 with Tk 8.6.16 passed these checks. The first injects a widget construction
failure, restores the source and sends the draft after typing at the saved cursor.
The second simulates a bundled interpreter. Check F5 and settings in the actual Windows
executable separately. The third uses a stale cache and rejects any fetch attempt.

## Room protocol checks

Run `python3 test_swarm.py TestProtocol TestCli.test_watch_routes_attention_without_consuming_manager_reads TestCli.test_watch_waits_past_chatter_for_boss`.
On Linux with Python 3.14.10 these checks passed. The two installed clients produced identical
protocols for the same room and callsign. For a live check, address an idle worker, then ask the manager
to finish. Check that the worker answers once and each active worker signs off before the manager closes.
