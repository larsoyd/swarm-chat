import fcntl
import json
import os
import re
import time
from pathlib import Path

MAX_TEXT = 400
SYSTEM = "swarm"
BOSS = "boss"
BOSS_NAME = "THE_BOSS"


def label(name):
    return BOSS_NAME if name == BOSS else name


def ident(name):
    return BOSS if name and name.lower() in (BOSS, BOSS_NAME.lower()) else name


def root():
    return Path(os.environ.get("SWARM_ROOT") or f"/tmp/claude-{os.getuid()}/swarm")


def room_dir(room):
    d = root() / room
    if not (d / "chat.jsonl").exists():
        raise SystemExit(f"refused: no room {room!r} under {root()}")
    return d


def post(room, sender, text, to=None, kind="msg", image=None):
    text, sender, to = " ".join(text.split()), ident(sender), ident(to)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + f" [cut {len(text) - MAX_TEXT} chars]"
    msg = {"ts": round(time.time(), 3), "from": sender, "to": to, "text": text, "type": kind}
    if image:
        msg.update(type="image", image=os.path.abspath(image))
    d = room_dir(room)
    with open(d / "chat.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fd = os.open(d / "chat.jsonl", os.O_WRONLY | os.O_APPEND)
        try:
            os.write(fd, (json.dumps(msg, ensure_ascii=False) + "\n").encode())
        finally:
            os.close(fd)
    return msg


def claims(room):
    f = room_dir(room) / "claims.json"
    return json.loads(f.read_text()) if f.exists() else {}


def claim(room, who, task, release=False):
    task, who = " ".join(task.lower().split()), ident(who)
    d = room_dir(room)
    with open(d / "chat.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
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
    if owner is None or release:
        post(room, who, ("released " if release else "claimed ") + task)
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
    text = re.sub(r"@(?i:boss)\b", "@" + BOSS_NAME, m["text"])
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
