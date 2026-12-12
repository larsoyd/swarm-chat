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
| Linux, X11 or XWayland | Supported | CI on `ubuntu-latest`, full suite on a private Xvfb |
| Windows x64 | Supported | CI on `windows-latest` (Windows Server 2025): suite from source, suite against the frozen exe, silent install and uninstall |
| macOS | Not supported | Untested |

Python 3.14 is what CI runs. The source runs on any Python 3 with Tk and Pillow. The Windows installer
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
| `swarm-chat-X.Y.Z-setup.exe` | Windows installer. Per-user, no admin rights. Installs into `%USERPROFILE%\.claude\skills\swarm-chat` |
| `swarm-chat-X.Y.Z-windows.zip` | Portable Windows skill with the executable and its runtime for Codex |
| `swarm-chat-X.Y.Z.tar.gz` | Source tarball made with `git archive` from the tag |
| `SHA256SUMS` | SHA-256 of each file |

Check a download:

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

```powershell
Get-FileHash swarm-chat-X.Y.Z-setup.exe -Algorithm SHA256
```

## Unsigned installer

The installer is not code-signed. Windows SmartScreen shows "Windows protected your PC" the first time.
Click **More info**, then **Run anyway**. Compare the file's hash with `SHA256SUMS` first if you want to be sure
it is the file from the release page.

Antivirus tools sometimes flag PyInstaller builds. If Microsoft Defender does, check the hash, then submit the file
to Microsoft as a false positive.

## Testing Windows locally

`packaging/windows/test-under-wine.sh` runs the suite under Wine on a private Xvfb with sound off. Give it an
Inno Setup installer as well and it builds `swarm.exe` and the setup, installs it in the Wine prefix and runs
the CLI and window tests against the installed exe:

```bash
packaging/windows/test-under-wine.sh /path/to/workdir /path/to/python-3.14.x-amd64.exe /path/to/innosetup-6.x.exe
```

Wine is a smoke test. The `windows-latest` CI job is the real check.
