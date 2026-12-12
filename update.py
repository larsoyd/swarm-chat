import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

LATEST = "https://api.github.com/repos/larsoyd/swarm-chat/releases/latest"
FROZEN = getattr(sys, "frozen", False)
HOME = Path(sys.executable if FROZEN else __file__).resolve().parent
PAYLOAD = "windows.zip" if FROZEN else "skill.zip"
SPARE = "-update"
# one lookup per period across windows and reloads, unauthenticated GitHub allows 60 an hour
MAX_AGE = 6 * 3600


class Refused(Exception):
    pass


def current(home=HOME):
    try:
        version = (home / "VERSION").read_text().strip()
    except OSError:
        return None
    return version if re.fullmatch(r"\d+\.\d+\.\d+", version) else None


def newer(release, home=HOME):
    have = current(home)
    return have is not None and key(release["version"]) > key(have)


def key(version):
    return tuple(map(int, version.split(".")))


def get(url, secs):
    req = urllib.request.Request(url, headers={"User-Agent": "swarm-chat-updater",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=secs) as r:
        return r.read()


def latest():
    doc = json.loads(get(os.environ.get("SWARM_UPDATE_URL", LATEST), 15))
    version = doc["tag_name"].removeprefix("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise Refused(f"release tag {doc['tag_name']!r} is not vX.Y.Z")
    assets = {a["name"]: a["browser_download_url"] for a in doc["assets"]}
    return {"version": version, "page": doc.get("html_url"), "assets": assets}


def cached(cache):
    try:
        saved = json.loads(cache.read_text())
        if 0 <= time.time() - saved["checked"] < MAX_AGE:
            return saved["release"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    release = latest()
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_name(cache.name + SPARE)
    tmp.write_text(json.dumps({"checked": time.time(), "release": release}))
    os.replace(tmp, cache)
    return release


def require_install(home):
    if current(home) is None or (home / ".git").exists():
        raise Refused(f"{home} is not an installed release, it has no VERSION")


def fetch(release, into):
    version, assets = release["version"], release["assets"]
    name = f"swarm-chat-{version}-{PAYLOAD}"
    if name not in assets or "SHA256SUMS" not in assets:
        raise Refused(f"release {version} has no {name} or SHA256SUMS")
    sums = {}
    for line in get(assets["SHA256SUMS"], 30).decode().splitlines():
        digest, _, file = line.partition(" ")
        sums[file.strip().lstrip("*")] = digest
    data = get(assets[name], 600)
    digest = hashlib.sha256(data).hexdigest()
    if digest != sums.get(name):
        raise Refused(f"checksum mismatch file={name} got={digest} want={sums.get(name)}")
    root = into.resolve()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            if not (root / info.filename).resolve().is_relative_to(root):
                raise Refused(f"unsafe path {info.filename!r} in {name}")
        z.extractall(root)
        for info in z.infolist():
            mode = info.external_attr >> 16 & 0o777
            if mode and not info.is_dir():
                os.chmod(root / info.filename, mode)
    if current(root) != version:
        raise Refused(f"{name} holds version {current(root)}, expected {version}")


def install(staged, home=HOME, secs=60):
    require_install(home)
    prune(home)
    files = sorted(p for p in staged.rglob("*") if p.is_file() and p.name != "VERSION")
    # VERSION goes last, so a copy that stops halfway is offered again
    for src in [*files, staged / "VERSION"]:
        dest = home / src.relative_to(staged)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".new" + SPARE)
        shutil.copy2(src, tmp)
        swap(tmp, dest, time.monotonic() + secs)
    return len(files) + 1


def swap(tmp, dest, deadline):
    while True:
        try:
            os.replace(tmp, dest)
            return
        except PermissionError as e:
            # windows will not overwrite a running exe or a loaded dll, but lets it be renamed
            try:
                os.replace(dest, dest.with_name(f"{dest.name}.{os.getpid()}.old{SPARE}"))
            except OSError:
                if time.monotonic() > deadline:
                    raise Refused(f"cannot replace {dest}: {e}") from e
                time.sleep(0.5)


def prune(home):
    for path in [*home.rglob(f"*.new{SPARE}"), *home.rglob(f"*.old{SPARE}")]:
        try:
            path.unlink()
        except OSError:
            pass


def apply(release, home=HOME):
    require_install(home)
    with tempfile.TemporaryDirectory(prefix="swarm-update-") as tmp:
        fetch(release, Path(tmp))
        return install(Path(tmp), home)
