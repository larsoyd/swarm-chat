import json
import re
import subprocess
from pathlib import Path

import swarmlib as lib

FILE = r"(?:[\w.-]+/)*[\w-][\w.-]*\.[A-Za-z][A-Za-z0-9]{0,7}"
LINES = r"(?::(\d+)(?:-(\d+))?)?"
# a bare hash needs a letter and a digit so plain numbers and words stay text
HASH = r"(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,40}"
BARE = re.compile(rf"(?<![\w/.:-])(?:({FILE}){LINES}|({HASH}))(?![\w/-])")
PATH = re.compile(rf"({FILE}|(?:[\w.-]+/)+[\w.-]+){LINES}")
IDENT = re.compile(r"(?:\w+\.)*([A-Za-z_]\w*)(?:\(\))?")
ROWS, WIDE, STAT = 12, 120, 16


def file_ref(m):
    a = int(m[2] or 0)
    return "file", m[1], a, int(m[3] or a)


def bare_refs(text):
    return [(m.start(), m.end(), file_ref(m) if m[1] else ("commit", m[4])) for m in BARE.finditer(text)]


def candidates(code):
    out = []
    m = PATH.fullmatch(code)
    if m:
        out.append(file_ref(m))
    if re.fullmatch(HASH, code):
        out.append(("commit", code))
    m = IDENT.fullmatch(code)
    if m:
        out.append(("ident", m[1]))
    return out


def span(total, a, b, n=ROWS):
    if not a:
        return 1, min(total, n)
    start = max(1, min(a, (a + b) // 2 - n // 2 + 1, total - n + 1))
    return start, min(total, start + n - 1)


def replied(history, i, name):
    # the latest earlier message from name, one that mentions the sender wins
    me = lib.label(history[i]["from"])
    earlier = [m for m in history[:i] if m["from"] == name]
    for m in reversed(earlier):
        if re.search(rf"@{re.escape(me)}\b", lib.addressed(m), re.I):
            return m
    return earlier[-1] if earlier else None


def place(x, y, w, h, sw, sh, off=16):
    px = x + off if x + off + w <= sw else x - off - w
    py = y + off if y + off + h <= sh else y - off - h
    return max(0, min(px, sw - w)), max(0, min(py, sh - h))


def wrap(segments, measure, width):
    # word wraps (text, tag) pieces into lines no wider than width, measure(text, tag) gives the width
    lines, line, used = [], [], 0

    def add(piece, tag):
        if line and line[-1][1] == tag:
            line[-1] = (line[-1][0] + piece, tag)
        else:
            line.append((piece, tag))

    for text, tag in segments:
        for word in re.findall(r"\S+\s*|\s+", text):
            while word:
                size = measure(word.rstrip(), tag)
                if used and used + size > width:
                    lines.append(line)
                    line, used = [], 0
                    continue
                cut = len(word)
                while cut > 1 and measure(word[:cut].rstrip(), tag) > width:
                    cut -= 1
                add(word[:cut], tag)
                used += measure(word[:cut], tag)
                word = word[cut:]
                if word:
                    lines.append(line)
                    line, used = [], 0
    return lines + [line] if line else lines


def toplevel(cwd):
    try:
        r = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                           timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return cwd
    return r.stdout.strip() if r.returncode == 0 else cwd


def record(d, cwd):
    (d / "project.json").write_text(json.dumps({"dir": toplevel(cwd)}))


def project(d):
    try:
        p = Path(json.loads((d / "project.json").read_text())["dir"])
    except (OSError, ValueError, KeyError):
        return None
    return p if p.is_dir() else None


def git(project, *args):
    try:
        r = subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, errors="replace",
                           timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def find(project, path):
    root = project.resolve()
    p = (root / path).resolve()
    if p.is_relative_to(root) and p.is_file():
        return p.relative_to(root).as_posix()
    if ".." in Path(path).parts:
        return None
    hits = (git(project, "ls-files", "-z", "--", f":(glob)**/{path}") or "").split("\0")
    hits = sorted((h for h in hits if h), key=lambda h: (len(h), h))
    return hits[0] if hits else None


def view(project, rel, a, b):
    lines = (project / rel).read_text(errors="replace").splitlines()
    start, end = span(len(lines), a, b)
    rows = [(str(n), lines[n - 1].expandtabs(4)[:WIDE], a <= n <= b) for n in range(start, end + 1)]
    return f"{rel}:{a}" if a else rel, rows


def lookup(project, refs):
    # first ref that resolves wins: (kind, title, rows of (gutter, text, hot)), None when nothing does
    for ref in refs:
        if ref[0] == "file":
            rel = find(project, ref[1])
            if rel:
                return "file", *view(project, rel, ref[2], ref[3])
        elif ref[0] == "commit":
            if git(project, "cat-file", "-e", f"{ref[1]}^{{commit}}") is None:
                continue
            out = git(project, "show", "--stat", "--date=short", "--format=%h %an %ad%n%s", ref[1]) or ""
            lines = [line[:WIDE] for line in out.splitlines() if line.strip()][:STAT]
            return "commit", lines[0], [("", line, i == 0) for i, line in enumerate(lines[1:])]
        else:
            out = git(project, "grep", "-n", "-I", "-w", "-E", f"(def|class) {ref[1]}")
            if out:
                rel, n, _ = out.splitlines()[0].split(":", 2)
                return "def", *view(project, rel, int(n), int(n))
    return None
