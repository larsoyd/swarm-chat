"""Build the native offline swarm-chat installer with Qt Installer Framework."""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
IFW = ROOT / "packaging" / "ifw"
SUFFIX = {"linux": "linux.run", "darwin": "macos.app", "win32": "setup.exe"}


def stage(data, version):
    if sys.platform == "win32":
        build = ROOT / "build"
        build.mkdir(exist_ok=True)
        shutil.copy2(ROOT / "swarm", build / "swarm.py")
        subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
             "--distpath", DIST, "--workpath", build / "pyinstaller", "packaging/windows/swarm.spec"],
            cwd=ROOT, check=True, timeout=600,
        )
        skill = DIST / "swarm"
    else:
        skill = data
        skill.mkdir()
        for name in ("swarm", "chat.py", "emotes.py", "hover.py", "protocol.py", "settings.py", "swarmlib.py",
                     "update.py"):
            shutil.copy2(ROOT / name, skill)
        (skill / "badges").mkdir()
        for badge in (ROOT / "badges").glob("*.png"):
            shutil.copy2(badge, skill / "badges")
    for name in ("SKILL.md", "README.md", "LICENSE"):
        shutil.copy2(ROOT / name, skill)
    (skill / "VERSION").write_text(f"{version}\n")
    # the in-app updater installs this archive over an existing skill folder
    shutil.make_archive(str(DIST / f"swarm-chat-{version}-{'windows' if sys.platform == 'win32' else 'skill'}"),
                        "zip", skill)
    if sys.platform == "win32":
        shutil.copytree(skill, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="0.0.0", help="release number X.Y.Z")
    parser.add_argument("--binarycreator", default="binarycreator", help="path to Qt IFW binarycreator")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", args.version):
        parser.error("expected a numeric version X.Y.Z")
    if sys.platform not in SUFFIX:
        parser.error("build on Linux, macOS or Windows")
    creator = shutil.which(args.binarycreator)
    if not creator:
        parser.error("Qt IFW binarycreator missing, specify --binarycreator PATH")
    DIST.mkdir(exist_ok=True)
    target = DIST / f"swarm-chat-{args.version}-{SUFFIX[sys.platform]}"
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "config.xml"
        packages = Path(tmp) / "packages"
        package = packages / "org.swarmchat.skill"
        meta = package / "meta"
        meta.mkdir(parents=True)
        stage(package / "data", args.version)
        shutil.copy2(IFW / "controller.js", config.parent)
        shutil.copy2(IFW / "style.qss", config.parent)
        shutil.copy2(ROOT / "badges" / "clanker-default-72.png", config.parent)
        shutil.copy2(IFW / "install.js", meta)
        shutil.copy2(IFW / "clients.ui", meta)
        for path in (config, meta / "package.xml"):
            xml = (IFW / path.name).read_text(encoding="utf-8")
            path.write_text(xml.format(version=args.version, date=date.today()), encoding="utf-8")
        subprocess.run([creator, "--offline-only", "-c", config, "-p", packages, target],
                       check=True, timeout=300)
    print(target)


if __name__ == "__main__":
    main()
