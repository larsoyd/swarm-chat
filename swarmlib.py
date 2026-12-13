import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import settings

WINDOWS = os.name == "nt"
MACOS = sys.platform == "darwin"
if WINDOWS:
    import ctypes
    import msvcrt
    from ctypes import wintypes
else:
    import fcntl

MAX_TEXT = 400
SYSTEM = "swarm"
BOSS = "boss"
BOSS_NAME = settings.load()["boss_name"]
# the room file keeps the id, THE_BOSS stays an alias when the user picks a name
BOSS_ALIASES = {BOSS, "the_boss", BOSS_NAME.lower()}
BOSS_AT = re.compile(rf"@(?:{'|'.join(map(re.escape, BOSS_ALIASES))})\b", re.I)
WINDOW_CLASS = "swarm-chat"
# tk capitalises the class of the main window, the other toplevels have to match it
WINDOW_X_CLASS = WINDOW_CLASS.capitalize()
BADGE_DIR = Path(__file__).resolve().parent / "badges"


def label(name):
    return BOSS_NAME if name == BOSS else name


def ident(name):
    return BOSS if name and name.lower() in BOSS_ALIASES else name


def command(path, frozen, windows=WINDOWS):
    # git bash sets MSYSTEM, powershell needs the call operator
    if windows and "MSYSTEM" not in os.environ:
        return f'& "{path}"' if frozen else f'python "{path}"'
    return shlex.quote(path) if frozen or not windows else f"python {shlex.quote(path)}"


def data_home():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def install_desktop(home, swarm):
    # tk capitalises the class, a wayland dock looks it up as the app id
    entry = "\n".join(["[Desktop Entry]", "Type=Application", "Name=swarm chat", f'Exec="{swarm}" start',
                       f"Icon={WINDOW_CLASS}", f"StartupWMClass={WINDOW_X_CLASS}", "NoDisplay=true", ""])
    files = {home / "applications" / f"{WINDOW_CLASS}.desktop": entry.encode()}
    for px in (36, 72):
        files[home / "icons" / "hicolor" / f"{px}x{px}" / "apps" / f"{WINDOW_CLASS}.png"] = \
            (BADGE_DIR / f"clanker-default-{px}.png").read_bytes()
    written = 0
    for path, data in files.items():
        if path.exists() and path.read_bytes() == data:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        written += 1
    return written


def root():
    base = Path(tempfile.gettempdir(), "claude") if WINDOWS else Path(f"/tmp/claude-{os.getuid()}")
    return Path(os.environ.get("SWARM_ROOT") or base / "swarm")


@contextmanager
def locked(d):
    with open(d / "chat.lock", "a") as f:
        if not WINDOWS:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield
            return
        # each LK_LOCK call retries for about 10 s, so this waits up to a minute
        for tries in range(6):
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                break
            except OSError:
                if tries == 5:
                    raise SystemExit(f"refused: {d / 'chat.lock'} stayed locked for 60s")
        try:
            yield
        finally:
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def spawn(argv, secs, **kw):
    if WINDOWS:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        return subprocess.Popen(argv, creationflags=flags, stdin=subprocess.DEVNULL, **kw)
    if MACOS:
        # alarm survives exec and keeps the recorded pid without requiring coreutils
        wrapper = "import os,signal,sys; signal.alarm(int(sys.argv[1])); os.execvp(sys.argv[2], sys.argv[2:])"
        watchdog = [sys.executable, "-I", "-S", "-c", wrapper]
    else:
        watchdog = ["timeout"]
    return subprocess.Popen([*watchdog, str(secs), *argv], start_new_session=True, stdin=subprocess.DEVNULL, **kw)


def started(pid):
    # creation time of a running windows process, None once it is gone
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    k.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    try:
        code, times = wintypes.DWORD(), (wintypes.FILETIME * 4)()
        if not k.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:
            return None
        if not k.GetProcessTimes(h, *(ctypes.byref(t) for t in times)):
            return None
        return times[0].dwHighDateTime << 32 | times[0].dwLowDateTime
    finally:
        k.CloseHandle(h)


def room_dir(room):
    d = root() / room
    if not (d / "chat.jsonl").exists():
        raise SystemExit(f"refused: no room {room!r} under {root()}")
    return d


_CODE_SPAN = re.compile(r"```[\s\S]*?```|``.*?``|`[^`\n]+`")
_MARKDOWN_STYLE = re.compile(r"\*\*[^*\n]+\*\*|(?:^|\s)#{1,6}\s+\S")


def style_error(text):
    """Return a refusal reason when chat prose contains em dashes or markdown formatting."""
    prose = _CODE_SPAN.sub("", text)
    if "\u2014" in prose or " \u2013 " in prose:
        return "em dashes are banned in chat; use short separate lines or periods"
    if _MARKDOWN_STYLE.search(prose):
        return "no markdown bold or headings in chat; write plain Twitch lines"
    return None


def chunks(text):
    while len(text) > MAX_TEXT:
        cut = text.rfind(" ", 0, MAX_TEXT + 1)
        if cut <= 0:
            cut = MAX_TEXT
        yield text[:cut]
        text = text[cut:].lstrip(" ")
    yield text


def post(room, sender, text, to=None, kind="msg", image=None):
    text, sender, to = " ".join(text.split()), ident(sender), ident(to)
    msgs = [{"ts": round(time.time(), 3), "from": sender, "to": to, "text": part, "type": kind}
            for part in chunks(text)]
    if image:
        msgs[0].update(type="image", image=os.path.abspath(image))
    d = room_dir(room)
    with locked(d):
        fd = os.open(d / "chat.jsonl", os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0))
        try:
            os.write(fd, "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in msgs).encode())
        finally:
            os.close(fd)


def claims(room):
    f = room_dir(room) / "claims.json"
    return json.loads(f.read_text()) if f.exists() else {}


def owners(room, minutes, now):
    # claim owners with their last post, one that never posted counts from the room's first line
    msgs, _ = read_from(room_dir(room) / "chat.jsonl", 0)
    last = {m["from"]: m["ts"] for m in msgs}
    tasks = {}
    for task, who in claims(room).items():
        if who not in ("manager", BOSS):
            tasks.setdefault(who, []).append(task)
    start = msgs[0]["ts"] if msgs else now
    return [(who, last.get(who, start), held, now - last.get(who, start) >= minutes * 60)
            for who, held in tasks.items()]


def claim(room, who, task, release=False):
    task, who = " ".join(task.lower().split()), ident(who)
    d = room_dir(room)
    with locked(d):
        held = claims(room)
        owner = held.get(task)
        if owner not in (None, who) or (release and owner is None):
            raise SystemExit(f"refused: {task!r} is claimed by {owner}" if owner else f"refused: {task!r} is not claimed")
        if release:
            del held[task]
        else:
            held[task] = who
        tmp = d / "claims.json.tmp"
        tmp.write_text(json.dumps(held, indent=1))
        os.replace(tmp, d / "claims.json")
    return task


def read_from(path, offset):
    # only whole lines, a half written tail waits for the next read
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read()
    end = data.rfind(b"\n") + 1
    msgs = [json.loads(l) for l in data[:end].splitlines() if l.strip()]
    return msgs, offset + end


def line(m):
    body = addressed(m)
    if m.get("type") == "image":
        body = f"[image] {m['image']} {body}".rstrip()
    return f"{time.strftime('%H:%M:%S', time.localtime(m['ts']))} {label(m['from'])}: {body}"


def addressed(m):
    text = BOSS_AT.sub("@" + BOSS_NAME, m["text"])
    to = m.get("to") and label(m["to"])
    if not to or re.match(rf"@{re.escape(to)}\b", text):
        return text
    return f"@{to} {text}"


def read_new(room, me):
    d = room_dir(room)
    cur = d / "cursors" / me
    offset = int(cur.read_text()) if cur.exists() else 0
    msgs, offset = read_from(d / "chat.jsonl", offset)
    cur.parent.mkdir(exist_ok=True)
    cur.write_text(str(offset))
    return [m for m in msgs if m["from"] != me]
