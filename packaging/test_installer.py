"""Exercise a native release artifact in disposable skill directories."""

import argparse
import os
import plistlib
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
CONFIRM = ["--confirm-command", "--default-answer"]


def app_executable(bundle):
    contents = bundle / "Contents"
    with (contents / "Info.plist").open("rb") as metadata:
        return contents / "MacOS" / plistlib.load(metadata)["CFBundleExecutable"]


def check_cli(skill, work):
    swarm = skill / ("swarm.exe" if WINDOWS else "swarm")
    env = dict(os.environ, SWARM_ROOT=str(work / "rooms"), SWARM_CONFIG=str(work / "settings.json"),
               SWARM_OFFLINE="1", SWARM_CLI=(skill / "swarm").as_posix())

    def run(*args):
        return subprocess.check_output(args, env=env, cwd=work, timeout=30)

    files = ["SKILL.md", "README.md", "LICENSE"]
    if not WINDOWS:
        files += ["swarm", "chat.py", "emotes.py", "hover.py", "protocol.py", "settings.py", "swarmlib.py", "update.py"]
        files.extend(badge.relative_to(ROOT) for badge in (ROOT / "badges").glob("*.png"))
    for name in files:
        if (skill / name).read_bytes() != (ROOT / name).read_bytes():
            raise RuntimeError(f"installed {name} differs from the checkout")
    if not (skill / "VERSION").read_text().strip():
        raise RuntimeError("installed VERSION is empty")
    run(swarm, "start", "--room", "ci", "--no-window")
    if WINDOWS:
        bash = os.environ.get("SWARM_GIT_BASH", "bash.exe")
        run("pwsh", "-NoProfile", "-Command", "& $env:SWARM_CLI post --room ci --as pwsh ready")
        run(bash, "-c", '"$SWARM_CLI" post --room ci --as bash ready')
        names = ["pwsh", "bash"]
    else:
        run(swarm, "post", "--room", "ci", "--as", "native", "ready")
        names = ["native"]
    output = run(swarm, "read", "--room", "ci", "--as", "manager")
    for name in names:
        if f"{name}: ready".encode() not in output:
            raise RuntimeError(f"missing post from {name} in {output!r}")
    run(swarm, "end", "--room", "ci")


def purge(maintenance, work):
    cmd = [maintenance, *CONFIRM, "purge"]
    if not WINDOWS:
        subprocess.run(cmd, cwd=work, check=True, timeout=90)
        return
    # Windows Defender / IFW can briefly fail to open the fresh maintenance tool right after install
    for tries in range(5):
        result = subprocess.run(cmd, cwd=work, timeout=90)
        if result.returncode == 0:
            return
        if tries < 4:
            time.sleep(1)
    raise subprocess.CalledProcessError(result.returncode, cmd)


def exercise(artifact, work):
    if MAC:
        subprocess.run(["ditto", "-x", "-k", artifact, work], check=True, timeout=60)
        artifact = app_executable(work / artifact.with_suffix(".app").name)

    checkout = work / "checkout"
    checkout.mkdir()
    marker = checkout / ".git"
    marker.write_text("keep")
    result = subprocess.run([artifact, "--root", checkout, "--confirm-command", "--accept-messages", "install"],
                            check=False, cwd=work, timeout=90)
    if result.returncode <= 0 or list(checkout.iterdir()) != [marker] or marker.read_text() != "keep":
        raise RuntimeError("installer did not safely reject a checkout")

    for attempt in range(2):
        # Isolate each attempt so Windows' detached self-deleter from attempt 0 cannot touch attempt 1
        skill = work / f"Skill test {attempt}" / ".agents" / "skills" / "swarm-chat"
        sentinel = skill / "my-notes.txt"
        subprocess.run([artifact, "--root", skill, *CONFIRM, "install"], cwd=work, check=True, timeout=120)
        maintenance = skill / ("maintenancetool.exe" if WINDOWS else "maintenancetool")
        if MAC:
            maintenance = app_executable(skill / "maintenancetool.app")
        if attempt == 0:
            check_cli(skill, work)
        else:
            sentinel.write_text("keep")
        purge(maintenance, work)
        # Windows finishes removing the maintenance tool after the command exits
        expected = {sentinel} if attempt else set()
        for _ in range(60):
            remaining = set(skill.glob("*"))
            if remaining == expected:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError(f"unexpected files after removal: {remaining}")
        if attempt and sentinel.read_text() != "keep":
            raise RuntimeError("uninstall changed a user file")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    # Qt rejects the tilde in Windows short paths
    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as directory:
        exercise(parser.parse_args().artifact.resolve(), Path(directory).resolve())
