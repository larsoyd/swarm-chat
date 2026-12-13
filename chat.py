#!/usr/bin/env python3
import argparse
import bisect
import ctypes
import gc
import importlib.util
import io
import json
import math
import os
import queue
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import weakref
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk
from pathlib import Path

HERE = str(Path(__file__).resolve().parent)
if (Path(HERE) / "components.xml").is_file():
    sys.dont_write_bytecode = True
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import emotes  # noqa: E402
import hover  # noqa: E402
import settings  # noqa: E402
import swarmlib as lib  # noqa: E402
import update  # noqa: E402

# chatterino dark theme
WINDOW, ROW, ALT, FG, DIM = "#111111", "#191919", "#222222", "#ffffff", "#8c7f7f"
INPUT, BORDER, HINT, THUMB = "#242424", "#333333", "#5d5555", "#575757"
SELECT, PICKED, HOVER, ACCENT, POP_ROWS, POP_CAP = "#505050", "#3a3a3a", "#2e2e2e", "#9146ff", 7, 30
MENTION = ("#4c2c31", "#503035")
OWN = ("#0e4371", "#134876")
# twitch default name colours as chatterino shows them on dark
PALETTE = ["#ff0000", "#c6c6ff", "#00ff00", "#d62929", "#ff7f50", "#9acd32", "#ff4500", "#3fc078",
           "#dea821", "#df7020", "#5f9ea0", "#6fb8ff", "#ff69b4", "#c493f0", "#00ff7f"]
FIXED = {lib.BOSS: "#ffd75f", lib.SYSTEM: DIM}
INPUT_LINES = 4
FAMILY, BASE_PT = "Segoe UI" if lib.WINDOWS else "Helvetica Neue" if lib.MACOS else "Liberation Sans", 11
MONO = "Consolas" if lib.WINDOWS else "Menlo" if lib.MACOS else "Liberation Mono"
CODE, LINK, HOT, UPDATE = "#b0cce9", "#7f8ca3", "#2c3442", "#2e7d32"


def _env_ms(name, default=300):
    try:
        v = int(os.environ.get(name, ""))
        return v if v > 0 else default
    except ValueError:
        return default


HOVER_MS, MENTION_WRAP, CODE_WRAP = _env_ms("SWARM_HOVER_MS"), 60, 100
# muted code colours for the dark theme, diffstat bars like git
SYNTAX_FG = {"kw": "#c49bd6", "str": "#9fc07f", "com": "#7c8590", "num": "#d7a26a", "name": "#7fb4e0",
             "add": "#3fb950", "del": "#f85149"}
# the same hues lifted for chips on the chat rows, every channel stays light
CHIP_FG = {"cmd": "#f0dcae", "flag": "#ecd0ff", "str": "#bcd9ac", "num": "#f0b0b0", "path": "#b4e4e4",
           "val": "#ecc3ac"}
SPLIT = re.compile(rf"(@\w+)|({hover.BARE.pattern})|{hover.NAME.pattern}")
POWERSHELL = (r"""\$[A-Za-z_]\w*\s*=\s*(?:"[^"\n`]*"|'[^'\n`]*')"""
              r"|\b[A-Za-z]+-\w+ +-\w+ +\w+(?:\.\w+)+"
              r"|\[\w+(?:\.\w+)*\]::\w+\((?:[^()\n`]|\([^()\n`]*\))*\)")
APPLESCRIPT = (r"\bset (?:the )?[\w ]+ to \([^\n`«]*«class [^«»\n`]{4}»\)"
               r"|«class [^«»\n`]{4}»|\bon run \w+\b")
COMMAND = r"""\b[\w.-]+\.exe(?: +-+[A-Za-z][\w-]*(?: +(?:"[^"\n`]*"|'[^'\n`]*'))?)+"""
CODE_SPAN = re.compile(r"```([\s\S]*?)```|``(.+?)``|`([^`\n]+)`|" + "|".join((POWERSHELL, APPLESCRIPT, COMMAND)))
FENCE_LANGS = frozenset({
    "python", "py", "js", "javascript", "ts", "typescript", "rust", "rs", "go", "c", "cpp", "c++",
    "cs", "c#", "csharp", "java", "ruby", "rb", "bash", "sh", "zsh", "fish", "ps1", "powershell",
    "sql", "json", "yaml", "yml", "toml", "xml", "html", "css", "md", "markdown", "diff", "patch",
    "txt", "text",
})


def split_spans(text):
    """Split text into (piece, is_code, lang) tuples for backticks and recognizable inline commands."""
    out, last = [], 0

    def add(piece, is_code, lang=None):
        if not is_code and out and not out[-1][1]:
            out[-1] = (out[-1][0] + piece, False, None)
        else:
            out.append((piece, is_code, lang))

    for m in CODE_SPAN.finditer(text):
        if m.start() > last:
            add(text[last:m.start()], False)
        code, lang = True, None
        if m[1] is not None:
            inner = m[1]
            if "\n" in inner:
                head, _, rest = inner.partition("\n")
                if re.fullmatch(r"[\w.+-]*", head.strip()):
                    lang = head.strip().lower() or None
                    inner = rest
            else:
                parts = inner.strip().split(None, 1)
                if len(parts) == 2 and parts[0].lower() in FENCE_LANGS:
                    tag = parts[0].lower()
                    first = parts[1].split(None, 1)[0]
                    if (tag not in {"go", "c"}
                            or first in hover.NON_SHELL_KW
                            or first.startswith(("#", "//", "{", "["))
                            or re.search(r"[=();<>]", parts[1])):
                        lang = tag
                        inner = parts[1]
            inner = inner.strip("\n")
        elif m[2] is not None:
            inner = m[2]
        else:
            inner = m[3] or m[0]
            if re.fullmatch(r"@\w+", inner):
                code = False
        add(inner, code, lang)
        last = m.end()
    if last < len(text):
        add(text[last:], False)
    return out


def split_code(text):
    """Split text into (piece, is_code) tuples for backticks and recognizable inline commands."""
    return [(piece, is_code) for piece, is_code, _ in split_spans(text)]
# tk centres the text inside a line that a tall emote stretches, so inline images centre too
INLINE = "center"


def name_font(size):
    # Tk exposes only two weights, but can select a semibold face by family name
    for family in dict.fromkeys((FAMILY, "Segoe UI", "Inter", "Noto Sans")):
        face = family + " Semibold"
        font = tkfont.Font(family=face, size=size)
        actual = font.actual()
        resolved = actual["family"].casefold()
        # fontconfig can report the base family and classify semibold as bold
        if resolved == face.casefold() or (resolved == family.casefold() and actual["weight"] == "bold"):
            return font
    return tkfont.Font(family=FAMILY, size=size, weight="bold")


def clock(ts):
    # strftime has no portable unpadded hour
    t = time.localtime(ts)
    return f"{t.tm_hour % 12 or 12}:{t.tm_min:02d} "


def show_at(at, length, last, rng, lo, hi):
    # typing delay that grows with length, after the last shown line, staggered, never past at + hi
    typed = at + min(hi, rng.uniform(lo, lo + (hi - lo) / 4) + (hi - lo) * length / 800)
    return min(at + hi, max(typed, last + rng.uniform(lo / 2, lo)))


def selection_bytes(data):
    # tk 8.6 gives hex fields, split in chunks to bound memory for large screenshots
    result = bytearray()
    start = 0
    while start < len(data):
        end = data.find(" ", start + 65536)
        if end < 0:
            end = len(data)
        result.extend(int(field, 16) for field in data[start:end].split())
        start = end + 1
    return result


def clipboard_image(root):
    from PIL import Image, ImageGrab
    try:
        if lib.WINDOWS or lib.MACOS:
            image = ImageGrab.grabclipboard()
            if isinstance(image, list):
                if len(image) == 1 and Path(image[0]).suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}:
                    return Path(image[0])
                return None
            return image
        targets = root.clipboard_get(type="TARGETS").split()
        for mime in ("image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"):
            if mime in targets:
                data = root.clipboard_get(type=mime)
                if isinstance(data, str):
                    data = selection_bytes(data)
                return Image.open(io.BytesIO(data))
    except (tk.TclError, OSError, ValueError, Image.DecompressionBombError):
        return None
    return None


def icons():
    # windows would squash the icon to 16 and 32 px itself and lose the eyes, so it gets exact sizes
    if not lib.WINDOWS:
        return [tk.PhotoImage(file=emotes.BADGE_DIR / f"clanker-default-{px}.png") for px in (72, 36)]
    from PIL import Image, ImageTk
    with Image.open(emotes.BADGE_DIR / "clanker-default-72.png") as im:
        return [ImageTk.PhotoImage(im.convert("RGBA").resize((px, px), Image.LANCZOS)) for px in (32, 16)]


# options whose values are badges, mapped to the badge each value wears
BADGE_CHOICES = {"boss_badge": "{}", "boss_clanker": "clanker-{}"}
# text options and pickers that hold a file path get a browse dialog with these file types
PICK_FILES = {
    "boss_clanker_image": [("PNG images", "*.png"), ("All files", "*")],
    "attach_image": [("Images", "*.png *.jpg *.jpeg *.webp *.gif *.bmp"), ("All files", "*")],
}
PICK_TITLES = {"attach_image": "Attach image"}
# the portal file chooser stays open this long before the pick counts as cancelled
PICK_SECS = 1800
# the portal answers only the connection that asked, so one process subscribes, calls and waits
PICK_HELPER = """
import json, os, sys
try:
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
except Exception as e:
    print(f"{type(e).__name__}: {e}", file=sys.stderr)
    sys.exit(3)
parent, title, types = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
token = f"swarm{os.getpid()}"
path = f"/org/freedesktop/portal/desktop/request/{bus.get_unique_name()[1:].replace('.', '_')}/{token}"
loop, got = GLib.MainLoop(), []
bus.signal_subscribe(None, "org.freedesktop.portal.Request", "Response", path, None, 0,
                     lambda *a: got.extend(a[5].unpack()) or loop.quit())
filters = [(name, [(0, pattern) for pattern in glob.split()]) for name, glob in types]
opts = {"handle_token": GLib.Variant("s", token), "filters": GLib.Variant("a(sa(us))", filters),
        "current_filter": GLib.Variant("(sa(us))", filters[0]), "modal": GLib.Variant("b", True)}
try:
    bus.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                  "org.freedesktop.portal.FileChooser", "OpenFile", GLib.Variant("(ssa{sv})", (parent, title, opts)),
                  GLib.VariantType("(o)"), 0, 10000, None)
except GLib.Error as e:
    print(e.message, file=sys.stderr)
    sys.exit(3)
loop.run()
print(json.dumps(got[1].get("uris", [])))
sys.exit(min(got[0], 2))
"""


def window_id(win):
    # unless a wm reparents, tk names its inner window, the toplevel is its x11 parent
    if win.tk.call("tk", "windowingsystem") != "x11":
        return ""
    try:
        x = ctypes.CDLL("libX11.so.6")
        x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = ctypes.c_void_p, [ctypes.c_char_p]
        x.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong, *[ctypes.c_void_p] * 4]
        x.XFree.argtypes = x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        dpy = x.XOpenDisplay(win.winfo_screen().encode())
        if not dpy:
            return ""
        up, kids, n = ctypes.c_ulong(), ctypes.c_void_p(), ctypes.c_uint()
        try:
            ok = x.XQueryTree(dpy, win.winfo_id(), ctypes.byref(ctypes.c_ulong()), ctypes.byref(up),
                              ctypes.byref(kids), ctypes.byref(n))
            if kids:
                x.XFree(kids)
        finally:
            x.XCloseDisplay(dpy)
    except Exception as e:
        log(f"window id failed err={e!r}")
        return ""
    return f"x11:{up.value:x}" if ok and up.value else ""


def pick_file(key, parent):
    # the picked paths, empty on cancel, None when the tk dialog has to ask instead
    title = PICK_TITLES.get(key) or settings.SPEC[key][2]
    try:
        proc = lib.spawn(["/usr/bin/python3", "-I", "-c", PICK_HELPER, parent, title,
                          json.dumps(PICK_FILES[key])], PICK_SECS, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True)
        out, err = proc.communicate()
        code = proc.returncode
    except OSError as e:
        code, out, err = type(e).__name__, "[]", str(e)
    paths = [urllib.parse.unquote(urllib.parse.urlsplit(u).path) for u in json.loads(out or "[]")]
    why = f" why={' '.join(err.split())[-200:]!r}" if code not in (0, 1) else ""
    log(f"browse kind=portal key={key} code={code} path={paths[0] if paths else ''}{why}")
    return paths if code in (0, 1) else None


def pick_with_fallback(win, key, on_picked, on_done=None):
    """Open the native portal file picker off the UI thread, falling back to Tk if unavailable."""
    def wait(done):
        if not win.winfo_exists():
            return
        try:
            paths = done.get_nowait()
        except queue.Empty:
            win.after(100, wait, done)
            return
        ask(paths)

    def ask(paths):
        if not win.winfo_exists():
            return
        # the tk dialog only when no portal answered, a cancel there leaves the caller alone
        if paths is None:
            title = PICK_TITLES.get(key)
            kw = {"parent": win, "filetypes": PICK_FILES[key], **({"title": title} if title else {})}
            path = filedialog.askopenfilename(**kw)
            log(f"browse kind=tk key={key} path={path}")
            paths = [path] if path else []
        if paths:
            on_picked(paths[0])
        if on_done:
            on_done()

    if lib.WINDOWS or lib.MACOS:
        return ask(None)
    done, parent = queue.Queue(), window_id(win)
    threading.Thread(target=lambda: done.put(pick_file(key, parent)), daemon=True).start()
    wait(done)


def at_hits(query, recent):
    # names that start with the query first, the latest speaker first among equals
    q = query.lower()
    names = sorted((n for n in recent if q in n.lower()), key=lambda n: not n.lower().startswith(q))
    return ["@" + n for n in names[:POP_CAP]]


def spin(key):
    lo, hi = settings.LIMITS.get(key, (0, 100000))
    return {"from_": lo, "to": hi, "increment": 0.1 if type(settings.DEFAULTS[key]) is float else 1}


def draw_gear(canvas, px, colour):
    # eight teeth round a hub, drawn so no font has to carry a gear glyph
    c, pts = px / 2, []
    for i in range(32):
        r, a = c * (1 if i % 4 in (1, 2) else 0.7), (i - 0.5) * math.pi / 16
        pts += [c + r * math.cos(a), c + r * math.sin(a)]
    canvas.create_polygon(pts, fill=colour, outline="", tags="gear")
    canvas.create_oval(c * 0.7, c * 0.7, c * 1.3, c * 1.3, fill=WINDOW, outline="")


def log(msg):
    print(f"[chat] {msg}", file=sys.stderr, flush=True)


# selects the file once explorer lists it, 3 means the deadline passed with the folder open
EXPLORER_SELECT = r"""
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject Shell.Application
$folder = $shell.NameSpace($env:SWARM_REVEAL_DIR)
if (-not $folder) { exit 2 }
$item = $folder.ParseName($env:SWARM_REVEAL_NAME)
if (-not $item) { exit 2 }
$dir = $folder.Self.Path
$on = { @($shell.Windows() | Where-Object { try { $_.Document.Folder.Self.Path -eq $dir } catch { $false } }) }
if (-not (& $on)) { $shell.Open($dir) }
$kept = 0; $deadline = (Get-Date).AddSeconds(8)
while ($kept -lt 2) {
  if ((Get-Date) -gt $deadline) { exit 3 }
  Start-Sleep -Milliseconds 250
  $w = (& $on) | Select-Object -Last 1
  $sel = @()
  try { $s = $w.Document.SelectedItems(); $sel = @(for ($i = 0; $i -lt $s.Count; $i++) { $s.Item($i).Path }) } catch {}
  if ($sel.Count -eq 1 -and $sel[0] -eq $item.Path) { $kept++; continue }
  # select, deselect the others, scroll to it and focus it
  $kept = 0; try { $w.Document.SelectItem($item, 1 + 4 + 8 + 16) } catch {}
}
"""


def freed(ref):
    # the old chat's photos and fonts go now, not at some later collection
    gc.collect()
    log(f"reload freed={'no' if ref() else 'yes'}")


class Emotes:
    # network and decoding run on threads, the tk side only drains self.done
    def __init__(self, view):
        self.view, self.dir = view, emotes.cache_dir()
        self.codes = emotes.load_index(self.dir, refresh=False)
        self.jobs, self.done = queue.Queue(), queue.Queue()
        self.photos, self.frames, self.tags, self.failed, self.gen = {}, {}, {}, set(), 0
        self.urls, self.paths = {}, {}
        self.ticker, self.shown = emotes.Ticker(60), {}
        self.font = emotes.emoji_font()
        log(f"emoji source={'font path=' + self.font if self.font else 'twemoji'}")
        threading.Thread(target=self.refresh, daemon=True).start()
        threading.Thread(target=self.work, daemon=True).start()

    def stop(self):
        self.jobs.put(None)

    def refresh(self):
        self.done.put(("index", emotes.load_index(self.dir)))

    def work(self):
        for key, urls, height, gen in iter(self.jobs.get, None):
            t = time.monotonic()
            try:
                if key[0].startswith("thumb:"):
                    self.done.put(("img", key, emotes.fit(urls[0], 420, 300), gen, time.monotonic() - t))
                    continue
                if key[0].startswith("full:"):
                    self.done.put(("img", key, emotes.fit(urls[0], *height, count=1), gen, time.monotonic() - t))
                    continue
                if key[0].startswith("emoji:"):
                    self.done.put(("img", key, emotes.emoji_frames(urls[0], height, self.dir, self.font), gen,
                                   time.monotonic() - t))
                    continue
                layers = []
                for url in urls:
                    path = Path(url) if emotes.local(url) else emotes.image_file(self.dir, url)
                    if path is None:
                        raise OSError(f"no image at {url}")
                    if key[0].startswith(("badge:", "pop:")):
                        layers.append(emotes.frames(path, height))
                    else:
                        # emotes keep their own size like chatterino, remote ones are fetched at 2x
                        src = 1 if emotes.local(url) else 2
                        layers.append(emotes.frames(path, scale=height / 28 / src))
                fr = layers[0]
                for top in layers[1:]:
                    fr = emotes.stack(fr, top)
                self.done.put(("img", key, fr, gen, time.monotonic() - t))
            except Exception as e:
                emotes.log(f"render failed key={' '.join(key)} err={type(e).__name__}: {e}")
                self.done.put(("img", key, None, gen, 0))

    def height(self, key):
        kind = key[0].partition(":")[0]
        if kind == "emoji":
            # emoji sit at text size like chatterino, emotes keep their own
            return self.view.font.metrics("linespace")
        return round({"badge": 18, "pop": 32}.get(kind, 28) * self.view.size / BASE_PT)

    def request(self, key, urls):
        self.urls[key] = urls
        self.jobs.put((key, urls, self.height(key), self.gen))

    def tag(self, key):
        if key not in self.tags:
            self.tags[key] = f"e{len(self.tags)}"
            emoji = key[0].startswith("emoji:")
            self.request(key, [key[0][6:]] if emoji else [self.codes[c][0] for c in key])
        return self.tags[key]

    def badge(self, name):
        # badges get their photo up front, it stays empty until the image lands
        key = ("badge:" + name,)
        if key not in self.photos:
            self.photos[key] = tk.PhotoImage()
            self.request(key, [emotes.badge_source(name, self.height(key))])
        return None if key in self.failed else self.photos[key]

    def pop(self, code):
        # popup rows show every emote at one big height
        key = ("pop:" + code,)
        if key not in self.photos:
            self.photos[key] = tk.PhotoImage()
            self.request(key, [self.codes[code][0]])
        return self.photos[key]

    def thumb(self, path, ts):
        key = (f"thumb:{ts}:{path}",)
        if key not in self.photos:
            self.photos[key], self.paths[key] = tk.PhotoImage(), path
            self.jobs.put((key, [path], None, self.gen))
        return None if key in self.failed else self.photos[key]

    def full(self, path, w, h):
        key = (f"full:{w}x{h}:{path}",)
        if key not in self.paths:
            self.paths[key] = path
            self.jobs.put((key, [path], (w, h), self.gen))
        return self.photos.get(key)

    def rezoom(self):
        self.gen += 1
        for key, urls in self.urls.items():
            if key[0].startswith("badge:"):
                urls = [emotes.badge_source(key[0][6:], self.height(key))]
            if key not in self.failed:
                self.request(key, urls)

    def drain(self):
        from PIL import ImageTk
        did = False
        while True:
            try:
                item = self.done.get_nowait()
            except queue.Empty:
                return did
            if item[0] == "index":
                fresh, self.codes = item[1].keys() != self.codes.keys(), item[1]
                if fresh:
                    self.view.rebuild()
                    did = True
                continue
            _, key, fr, gen, secs = item
            kind, _, name = key[0].partition(":")
            if gen != self.gen and kind != "full":
                continue
            did = True
            if kind == "full" and fr:
                self.photos[key] = ImageTk.PhotoImage(fr[0][0])
                self.view.hover.landed()
                continue
            if fr is None:
                self.failed.add(key)
                if key in self.tags:
                    self.view.text.tag_delete(self.tags[key])
                elif kind == "badge":
                    n = self.view.drop_images(self.photos[key])
                    log(f"badge dropped badge={name} instances={n}")
                elif kind == "thumb":
                    self.view.drop_images(self.photos[key], f"[image missing: {self.paths[key]}]")
                    log(f"image missing path={self.paths[key]}")
                elif kind == "full":
                    log(f"hover image failed path={self.paths[key]}")
                continue
            if kind == "thumb":
                log(f"image shown path={self.paths[key]} size={fr[0][0].width}x{fr[0][0].height} frames={len(fr)}")
            self.frames[key] = ([ImageTk.PhotoImage(f) for f, _ in fr], [d for _, d in fr])
            w, h = fr[0][0].size
            new = key not in self.photos
            if new:
                self.photos[key] = tk.PhotoImage(width=w, height=h)
            photo = self.photos[key]
            photo.blank()
            photo.configure(width=w, height=h)
            self.shown[key] = -1
            self.paint(key, 0)
            if new:
                self.view.swap_in(self.tags[key], photo)
            self.use(key)
            emotes.log(f"loaded key={' '.join(key)} frames={len(fr)} size={w}x{h} ms={secs * 1000:.0f}")

    def paint(self, key, i):
        if self.shown.get(key) != i:
            self.photos[key].tk.call(self.photos[key], "copy", self.frames[key][0][i], "-compositingrule", "set")
            self.shown[key] = i

    def animate(self):
        now = time.monotonic() * 1000
        for key in self.ticker.live:
            self.paint(key, emotes.frame_at(self.frames[key][1], now))

    def use(self, key):
        if key in self.frames and len(self.frames[key][0]) > 1:
            dropped = self.ticker.touch(key)
            if dropped:
                self.paint(dropped, 0)


class Lookups:
    # file and git lookups for code hovers run on a thread, results are cached per token
    def __init__(self, view, project):
        self.view, self.project = view, project
        self.found, self.jobs, self.done = {}, queue.Queue(), queue.Queue()
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        for token, refs in iter(self.jobs.get, None):
            t = time.monotonic()
            try:
                got = hover.lookup(self.project, refs)
            except Exception as e:
                log(f"lookup failed ref={token} err={type(e).__name__}: {e}")
                got = None
            self.done.put((token, got, time.monotonic() - t))

    def stop(self):
        self.jobs.put(None)

    def request(self, token, refs):
        if token not in self.found:
            self.found[token] = None
            self.jobs.put((token, refs))
        return self.found[token]

    def drain(self):
        did = False
        while True:
            try:
                token, got, secs = self.done.get_nowait()
            except queue.Empty:
                return did
            did = True
            self.found[token] = got
            log(f"lookup ref={token} kind={got[0] if got else 'none'} ms={secs * 1000:.0f}")
            if got:
                self.view.linked(token)
                self.view.hover.landed()


class Hover:
    # one borderless frame by the mouse, shared by image, mention and code hovers
    def __init__(self, chat):
        self.chat, self.key, self.job, self.shown, self.at = chat, None, None, False, (0, 0)
        self.top = top = tk.Toplevel(chat.tk, class_=lib.WINDOW_X_CLASS, bg=BORDER, padx=1, pady=1)
        # without its own title a toplevel made after a reload takes the chat title
        top.title("swarm hover")
        top.overrideredirect(True)
        top.withdraw()
        self.pic = tk.Label(top, bg=ROW, bd=0)
        self.text = tk.Text(top, bg=ROW, fg=FG, relief="flat", highlightthickness=0, padx=8, pady=6, cursor="arrow",
                            takefocus=0)
        self.text.tag_configure("dim", foreground=DIM)
        self.text.tag_configure("hot", background=HOT)
        for kind, colour in SYNTAX_FG.items():
            self.text.tag_configure("s:" + kind, foreground=colour)
        top.bind("<Map>", lambda e: e.widget is top and log(f"hover mapped at={top.winfo_rootx()},{top.winfo_rooty()}"))

    def over(self, key, x, y):
        self.at = x, y
        if key == self.key:
            if self.shown:
                self.move()
            return
        self.hide("moved")
        self.key, self.job = key, self.chat.tk.after(HOVER_MS, self.show)

    def landed(self):
        # a decode or lookup finished, show it if the mouse still waits on it
        if self.key and not self.job and not self.shown:
            self.show()

    def show(self):
        self.job = None
        got = self.chat.content(self.key)
        if not got:
            return
        kind, what, info = got
        self.pic.pack_forget()
        self.text.pack_forget()
        if kind == "image":
            self.pic.configure(image=what)
            self.pic.pack()
        else:
            self.fill(*what)
        # sized and placed while withdrawn, then mapped once on screen: a map off screen blanks wayfire
        box = self.move()
        self.top.deiconify()
        self.top.lift()
        self.shown = True
        log(f"hover kind={kind} {info} box={box}")

    def fill(self, rows, font, width, height):
        t = self.text
        t.configure(state="normal", font=font, wrap="none")
        t.delete("1.0", "end")
        for row in rows:
            for piece, tags in row:
                if isinstance(piece, str):
                    t.insert("end", piece, tags)
                else:
                    t.image_create("end", image=piece, align=INLINE)
            t.insert("end", "\n")
        t.delete("end-2c")
        t.configure(width=width, height=height, state="disabled")
        t.pack()

    def move(self):
        self.top.update_idletasks()
        w, h = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        sw, sh = self.top.winfo_screenwidth(), self.top.winfo_screenheight()
        w, h = min(w, sw), min(h, sh)
        # kept inside the chat window, so it never spills onto the next monitor
        win = self.chat.tk
        wx, wy, ww, wh = win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(), win.winfo_height()
        px, py = self.at
        x, y, _, _ = hover.place(px - wx, py - wy, min(w, ww), min(h, wh), ww, wh)
        # larger than the window it is centred on it instead, still on screen
        x = wx + x if w <= ww else max(0, min(wx + (ww - w) // 2, sw - w))
        y = wy + y if h <= wh else max(0, min(wy + (wh - h) // 2, sh - h))
        # under the pointer it would take the leave and hide, so it goes by the screen as before
        if x <= px < x + w and y <= py < y + h:
            x, y, w, h = hover.place(px, py, w, h, sw, sh)
        self.top.geometry(f"{w}x{h}+{x}+{y}")
        self.top.update_idletasks()
        return f"{w}x{h}+{x}+{y}"

    def hide(self, why):
        if self.job:
            self.chat.tk.after_cancel(self.job)
        if self.shown:
            self.top.withdraw()
            log(f"hover hidden why={why}")
        self.key, self.job, self.shown = None, None, False


class Options:
    # chatterino style settings, every page and control comes from settings.SPEC
    def __init__(self, chat):
        self.chat, self.pages = chat, settings.pages()
        self.win = win = tk.Toplevel(chat.tk, class_=lib.WINDOW_X_CLASS, bg=WINDOW)
        # hidden until placed, a wm may put it where it first maps and ignore a later move
        win.withdraw()
        win.title("swarm options")
        # a pinned main window would otherwise cover the dialog
        win.transient(chat.tk)
        win.attributes("-topmost", chat.pin.get())
        self.font, self.head = tkfont.Font(family=FAMILY, size=11), tkfont.Font(family=FAMILY, size=13, weight="bold")
        self.list = tk.Listbox(win, bg=ROW, fg=FG, font=self.font, relief="flat", highlightthickness=0, width=14,
                               activestyle="none", exportselection=False, selectbackground=PICKED,
                               selectforeground=FG, borderwidth=0)
        self.list.grid(row=0, column=0, sticky="ns", padx=(8, 0), pady=8)
        self.vars = {k: tk.BooleanVar(value=v) if type(v) is bool else tk.StringVar(value=str(v))
                     for k, v in chat.cfg.items()}
        self.frames = {}
        for page, keys in self.pages.items():
            self.list.insert("end", "  " + page)
            self.frames[page] = self.page(page, keys)
        # the dialog takes the size of its largest page, so switching pages never clips or jumps
        win.update_idletasks()
        win.columnconfigure(1, weight=1, minsize=max(f.winfo_reqwidth() for f in self.frames.values()) + 32)
        win.rowconfigure(0, weight=1, minsize=max(f.winfo_reqheight() for f in self.frames.values()) + 16)
        bar = tk.Frame(win, bg=WINDOW)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 8))
        for text, fn, side, width in (("Apply", self.apply, "right", 8), ("Cancel", self.cancel, "right", 8),
                                      ("OK", self.ok, "right", 8), ("Reset to defaults", self.reset, "left", 18)):
            tk.Button(bar, text=text, command=fn, bg=INPUT, fg=FG, font=self.font, relief="flat", width=width,
                      activebackground=PICKED, activeforeground=FG, highlightthickness=0).pack(side=side, padx=(6, 0))
        self.list.bind("<<ListboxSelect>>", lambda _e: self.show(list(self.pages)[self.list.curselection()[0]]))
        win.bind("<Escape>", lambda _e: self.cancel())
        win.bind("<Return>", lambda _e: self.ok())
        win.protocol("WM_DELETE_WINDOW", self.cancel)
        self.list.selection_set(0)
        self.show(next(iter(self.pages)))
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        win.minsize(w, h)
        # centred over the chat window, pulled back on screen near an edge
        x = chat.tk.winfo_rootx() + (chat.tk.winfo_width() - w) // 2
        y = chat.tk.winfo_rooty() + (chat.tk.winfo_height() - h) // 2
        # wm geometry places the frame around the client area, offset by the chat window's frame
        fx, fy = (int(v) for v in re.findall(r"[+-](-?\d+)", chat.tk.wm_geometry()))
        ox, oy = chat.tk.winfo_rootx() - fx, chat.tk.winfo_rooty() - fy
        x, y = max(ox, min(x, win.winfo_screenwidth() - w)), max(oy, min(y, win.winfo_screenheight() - h))
        win.geometry(f"+{x - ox}+{y - oy}")
        win.deiconify()
        win.after(100, self.list.focus_force)

    def page(self, name, keys):
        f = tk.Frame(self.win, bg=WINDOW)
        f.columnconfigure(1, weight=1)
        tk.Label(f, text=name, bg=WINDOW, fg=FG, font=self.head).grid(row=0, column=0, columnspan=2, sticky="w",
                                                                      pady=(0, 8))
        # long labels wrap instead of pushing the controls out of the dialog
        wrap = self.font.measure("0") * 28
        for n, key in enumerate(keys, 1):
            label, var, kind = settings.SPEC[key][2], self.vars[key], type(settings.DEFAULTS[key])
            if kind is bool:
                box = tk.Checkbutton(f, text=label, variable=var, bg=WINDOW, fg=FG, font=self.font, selectcolor=INPUT,
                                     activebackground=WINDOW, activeforeground=FG, highlightthickness=1,
                                     highlightbackground=WINDOW, highlightcolor=ACCENT, wraplength=2 * wrap,
                                     justify="left")
                box.grid(row=n, column=0, columnspan=2, sticky="w", pady=2)
                # tk lets Return toggle a focused checkbutton, here it only means OK
                box.bind("<Return>", lambda _e: self.ok() or "break")
                continue
            tk.Label(f, text=label, bg=WINDOW, fg=FG, font=self.font, wraplength=wrap, justify="left").grid(
                row=n, column=0, sticky="w", pady=2)
            row = tk.Frame(f, bg=WINDOW)
            row.grid(row=n, column=1, sticky="ew", padx=(12, 0), pady=2)
            look = {"textvariable": var, "bg": INPUT, "fg": FG, "insertbackground": FG, "font": self.font,
                    "relief": "flat", "highlightthickness": 1, "highlightbackground": BORDER, "highlightcolor": ACCENT}
            if key in settings.CHOICES:
                self.choice(row, key, var).pack(fill="x")
            elif kind is str:
                if key in PICK_FILES:
                    self.browse(row, key, var).pack(side="right", padx=(4, 0))
                tk.Entry(row, width=24, **look).pack(side="left", fill="x", expand=True)
            else:
                tk.Spinbox(row, width=8, buttonbackground=INPUT, **spin(key), **look).pack(fill="x")
        return f

    def choice(self, row, key, var):
        box = tk.OptionMenu(row, var, *settings.CHOICES[key])
        box.configure(bg=INPUT, fg=FG, font=self.font, relief="flat", highlightthickness=1, highlightbackground=BORDER,
                      highlightcolor=ACCENT, activebackground=PICKED, activeforeground=FG, borderwidth=0, width=12)
        box["menu"].configure(bg=INPUT, fg=FG, font=self.font, activebackground=PICKED, activeforeground=FG,
                              relief="flat", borderwidth=0)
        if key in BADGE_CHOICES:
            self.pictures(box, key, var)
        return box

    def browse(self, row, key, var):
        return tk.Button(row, text="Browse...",
                         command=lambda: pick_with_fallback(self.win, key, var.set),
                         bg=INPUT, fg=FG, font=self.font, relief="flat",
                         activebackground=PICKED, activeforeground=FG, highlightthickness=1,
                         highlightbackground=BORDER, borderwidth=0)

    def pictures(self, box, key, var):
        # badge choices show the badge they pick, none and failed badges show a blank of the same width
        photos = {v: self.chat.emotes.badge(BADGE_CHOICES[key].format(v)) for v in settings.CHOICES[key] if v != "none"}
        # a badge wide spacer keeps the labels of rows without one in line
        box.blank = tk.PhotoImage(width=round(18 * self.chat.size / BASE_PT), height=1)
        # with an image tk reads width as pixels, so leave room for the longest name and its badge
        box.configure(width=max(self.font.measure(v) for v in settings.CHOICES[key]) + box.blank.width() +
                      box.winfo_pixels(box["padx"]), anchor="w")
        for i, v in enumerate(settings.CHOICES[key]):
            box["menu"].entryconfigure(i, image=photos.get(v) or box.blank, compound="left")
        # the button always carries an image, without one tk would read the width as characters
        show = lambda *_: box.configure(image=photos.get(var.get()) or box.blank, compound="left")
        var.trace_add("write", show)
        show()

    def show(self, page):
        for f in self.frames.values():
            f.grid_forget()
        self.frames[page].grid(row=0, column=1, sticky="nsew", padx=16, pady=8)
        self.current = page
        log(f"options page={page}")

    def reset(self):
        for key in self.pages[self.current]:
            self.vars[key].set(settings.DEFAULTS[key])

    def apply(self):
        cfg = self.chat.cfg
        new = {k: settings.coerce(k, var.get()) for k, var in self.vars.items()}
        new = {k: v for k, v in new.items() if v is not None}
        changed = [k for k in new if new[k] != cfg[k]]
        cfg.update(new)
        settings.save(settings.path(), cfg)
        for k, var in self.vars.items():
            var.set(cfg[k])
        log(f"options saved keys={','.join(changed) or 'none'} path={settings.path()}")

    def ok(self):
        self.apply()
        self.win.destroy()
        self.chat.reload("options")

    def cancel(self):
        self.win.destroy()
        log("options closed saved=no")


class Chat:
    def __init__(self, a, root=None, size=None, deadline=None):
        self.a, self.dir, self.room, self.poll = a, Path(a.dir), a.room, a.poll_ms
        self.offset, self.colours, self.agents, self.rows, self.history = 0, {}, {}, 0, []
        self.ready, self.cfg = False, settings.load()
        # agent lines that arrived but still wait for their typing delay, seeded so tests repeat
        self.waiting, self.last, self.replayed = [], 0.0, False
        self.rng = random.Random(os.environ.get("SWARM_DELAY_SEED"))
        self.starts, self.pictures, self.claimed = [], {}, None
        self.base, self.size = a.font_size, size or a.font_size
        # max hours count from the first start, a reload does not restart the clock
        self.deadline = deadline or time.monotonic() + a.max_hours * 3600
        # a hot reload keeps the root, a new x window would open on whichever monitor holds the mouse
        if root is None:
            root = tk.Tk(className=lib.WINDOW_CLASS)
            root.geometry(a.geometry or "720x680")
        self.tk, self.globals = root, []
        self.icons = icons()
        root.iconphoto(True, *self.icons)
        log(f"icon badge=clanker-default sizes={','.join(str(i.width()) for i in self.icons)}")
        root.configure(bg=WINDOW)
        self.font = tkfont.Font(family=FAMILY, size=self.size)
        self.bold = name_font(self.size)
        self.small = tkfont.Font(family=FAMILY, size=9)
        self.small_mono = tkfont.Font(family=MONO, size=self.size - 2)
        self.build_input(root)
        scroll = self.scrollbar(root)
        scroll.pack(side="right", fill="y")
        self.text = tk.Text(root, bg=ROW, fg=FG, wrap="word", relief="flat", highlightthickness=0, padx=0, pady=0,
                            font=self.font, yscrollcommand=scroll.set, state="disabled", cursor="xterm",
                            selectbackground=SELECT, inactiveselectbackground=SELECT, selectforeground="")
        self.text.pack(fill="both", expand=True)
        scroll.config(command=self.scrolled)
        self.follow = True
        for seq in ("<Button-4>", "<Button-5>", "<MouseWheel>", "<KeyRelease>"):
            self.text.bind(seq, lambda _e: self.tk.after_idle(self.update_follow), add="+")
        # selecting in the chat leaves the keyboard in the input box
        self.text.bind("<ButtonRelease-1>", lambda _e: self.entry.focus_set(), add="+")
        self.entry.bind("<<Copy>>", self.copy)
        for seq, pages in (("<Prior>", -1), ("<Next>", 1)):
            self.entry.bind(seq, lambda _e, n=pages: self.scrolled("scroll", n, "pages"))
        self.text.tag_configure("time", foreground=DIM)
        self.text.tag_configure("note", foreground=DIM)
        self.text.tag_configure("code", foreground=CODE, font=self.small_mono)
        for kind, colour in CHIP_FG.items():
            self.text.tag_configure("sh:" + kind, foreground=colour)
        for kind, colour in SYNTAX_FG.items():
            self.text.tag_configure("s:" + kind, foreground=colour)
        self.text.tag_configure("linked", underline=True, underlinefg=LINK)
        self.text.bind("<Motion>", self.hovered)
        self.text.tag_bind("ref", "<Button-1>", self.clicked)
        self.text.bind("<ButtonRelease-1>", self.named, add="+")
        self.text.bind("<Leave>", lambda _e: (self.hover.hide("leave"), self.point("none")))
        for seq in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            self.text.bind(seq, lambda _e: self.hover.hide("scroll"), add="+")
        self.hook("<FocusOut>", lambda _e: self.tk.after_idle(self.unfocused), every=False)
        self.restyle()
        self.build_popup(root)
        self.emotes = Emotes(self)
        self.hover = Hover(self)
        self.project = hover.project(self.dir)
        self.lookups = Lookups(self, self.project) if self.project else None
        for seq, step in (("plus", 1), ("equal", 1), ("KP_Add", 1), ("minus", -1), ("KP_Subtract", -1), ("0", 0)):
            self.hook(f"<Control-{seq}>", lambda _e, s=step: self.zoom(s))
        self.retitle()
        log(f"start room={self.room} font={FAMILY} size={self.size} line={self.font.metrics('linespace')} "
            f"emotes={len(self.emotes.codes)} "
            f"config={settings.path()}")
        log(f"project dir={self.project}")
        root.after(max(0, int((self.deadline - time.monotonic()) * 1000)), root.destroy)
        root.after(0, self.tick)
        root.after(20, self.animate)
        self.mtimes, self.pending = sources(), None
        if self.mtimes:
            root.after(1000, self.watch)
        self.hook("<F5>", lambda _e: self.reload("F5"))
        self.hook("<Control-comma>", lambda _e: self.options())
        self.dialog = None
        self.offered, self.updating, self.results = None, False, queue.Queue()
        if self.cfg["update_check"] and update.current() and os.environ.get("SWARM_OFFLINE") != "1":
            threading.Thread(target=self.find_update, daemon=True).start()
            root.after(500, self.offer_update)
        if a.pin:
            self.pin.set(True)
            self.toggle_pin()

    def scrollbar(self, root):
        # thumb only, no arrows, like chatterino
        style = ttk.Style(root)
        style.theme_use("clam")
        style.layout("Chat.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure("Chat.Vertical.TScrollbar", troughcolor=ROW, background=THUMB, bordercolor=ROW,
                        lightcolor=THUMB, darkcolor=THUMB, arrowsize=8, gripcount=0, borderwidth=0)
        style.map("Chat.Vertical.TScrollbar", background=[("active", "#616161")])
        return ttk.Scrollbar(root, orient="vertical", style="Chat.Vertical.TScrollbar")

    def build_input(self, root):
        bar = tk.Frame(root, bg=WINDOW)
        bar.pack(side="bottom", fill="x")
        self.pin = tk.BooleanVar()
        tk.Checkbutton(bar, text="pin", variable=self.pin, command=self.toggle_pin, bg=WINDOW, fg=DIM, font=self.small,
                       selectcolor=INPUT, activebackground=WINDOW, activeforeground=FG,
                       highlightthickness=0).pack(side="right", padx=(0, 6))
        gear = tk.Canvas(bar, width=18, height=18, bg=WINDOW, highlightthickness=0, cursor="hand2")
        draw_gear(gear, 18, DIM)
        gear.pack(side="right", padx=(0, 6))
        gear.bind("<Button-1>", lambda _e: self.options())
        gear.bind("<Enter>", lambda _e: gear.itemconfigure("gear", fill=FG))
        gear.bind("<Leave>", lambda _e: gear.itemconfigure("gear", fill=DIM))
        # packed left of the gear once a newer release is found
        self.update_button = tk.Label(bar, bg=UPDATE, fg=FG, font=self.small, padx=6, pady=1, cursor="hand2")
        self.update_button.bind("<Button-1>", lambda _e: self.install_update())
        tk.Button(bar, text="Upload Image", command=self.choose_image, bg=INPUT, fg=FG, font=self.small,
                  relief="flat", highlightthickness=0).pack(side="right", padx=(0, 6))
        self.pending_image = None
        self.attachment = tk.Button(bar, text=" ×", compound="left", command=self.clear_image,
                                    bg=INPUT, fg=FG, relief="flat", highlightthickness=0)
        self.box = box = tk.Frame(bar, bg=INPUT, highlightthickness=1, highlightbackground=BORDER, highlightcolor=BORDER)
        box.pack(side="left", fill="x", expand=True, padx=6, pady=6)
        # wraps and grows a line at a time up to INPUT_LINES, then scrolls
        self.entry = tk.Text(box, bg=INPUT, fg=FG, insertbackground=FG, relief="flat", highlightthickness=0,
                             font=self.font, wrap="word", undo=True, maxundo=-1, width=1, height=1, padx=0, pady=5,
                             selectbackground=SELECT, inactiveselectbackground=SELECT, selectforeground="")
        self.entry.pack(fill="x", padx=6)
        self.lines = 1
        self.hint = tk.Label(box, text=f"Send message as {lib.BOSS_NAME}...", bg=INPUT, fg=HINT, font=self.font)
        self.hint.bind("<Button-1>", lambda _e: self.entry.focus_set())
        self.entry.bind("<<Modified>>", self.changed)
        self.entry.bind("<Configure>", lambda _e: self.fit())
        self.show_hint()
        self.entry.bind("<Return>", self.send)
        for seq, fn in (("<Control-a>", self.select_all), ("<Control-BackSpace>", lambda: self.cut_word(True)),
                        ("<Control-Delete>", lambda: self.cut_word(False)), ("<<Paste>>", self.paste),
                        ("<Control-y>", lambda: self.entry.event_generate("<<Redo>>"))):
            self.entry.bind(seq, lambda _e, f=fn: (f(), self.entry.see("insert"), "break")[-1])
        self.cycle = None
        # tab completes in place and never moves focus out of the box
        for seq, fn in (("<Tab>", lambda: self.tab(1)), ("<ISO_Left_Tab>", lambda: self.tab(-1)),
                        ("<Shift-Tab>", lambda: self.tab(-1)), ("<Up>", lambda: self.step(-1)),
                        ("<Down>", lambda: self.step(1)), ("<Escape>", self.close_popup)):
            self.entry.bind(seq, lambda _e, f=fn: f())
        self.entry.focus_set()

    def build_popup(self, root):
        self.popbox = tk.Frame(root, bg=ROW, highlightthickness=1, highlightbackground=BORDER)
        self.popbar = ttk.Scrollbar(self.popbox, orient="vertical", style="Chat.Vertical.TScrollbar")
        self.pop = tk.Text(self.popbox, bg=ROW, fg=FG, relief="flat", wrap="none", cursor="hand2", font=self.font,
                           highlightthickness=0, padx=0, pady=0, takefocus=0, yscrollcommand=self.popbar.set)
        self.popbar.configure(command=self.pop.yview)
        self.pop.pack(side="left", fill="both", expand=True)
        self.hits, self.picked, self.query = [], 0, None
        self.pop.tag_configure("hover", background=HOVER, lmargincolor=HOVER)
        self.pop.tag_configure("pick", background=PICKED, lmargincolor=ACCENT)

    def typed(self):
        return self.entry.get("1.0", "end-1c")

    def word(self):
        before = self.entry.get("1.0", "insert")
        return re.search(r"\S*$", before)[0], len(before)

    def replace(self, a, b, text):
        self.entry.delete(f"1.0+{a}c", f"1.0+{b}c")
        self.entry.insert(f"1.0+{a}c", text)
        self.entry.mark_set("insert", f"1.0+{a + len(text)}c")

    def changed(self, _event):
        self.entry.edit_modified(False)
        self.show_hint()
        self.fit()
        self.tk.after_idle(self.suggest)

    def fit(self):
        n = min(INPUT_LINES, self.entry.count("1.0", "end", "update", "displaylines") or 1)
        if n != self.lines:
            self.lines = n
            self.entry.configure(height=n)
            log(f"input lines={n}")

    def select_all(self):
        self.entry.tag_add("sel", "1.0", "end-1c")
        self.entry.mark_set("insert", "end-1c")

    def cut_word(self, back):
        e = self.entry
        if back:
            e.delete(f"insert-{len(re.search(r'\S*\s*$', e.get('1.0', 'insert'))[0])}c", "insert")
        else:
            e.delete("insert", f"insert+{len(re.match(r'\s*\S*\s*', e.get('insert', 'end-1c'))[0])}c")

    def choose_image(self):
        pick_with_fallback(self.tk, "attach_image", self.attach_image, on_done=self.entry.focus_set)

    def attach_image(self, source):
        from PIL import Image, ImageTk
        try:
            if isinstance(source, Image.Image):
                image = source.convert("RGBA")
            else:
                with Image.open(source) as original:
                    image = original.convert("RGBA")
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            messagebox.showerror("Cannot attach image", str(exc), parent=self.tk)
            return
        preview = image.copy()
        preview.thumbnail((56, 36))
        self.pending_image = image
        self.attachment.photo = ImageTk.PhotoImage(preview, master=self.tk)
        self.attachment.configure(image=self.attachment.photo)
        self.attachment.pack(side="right", before=self.box, padx=(0, 6))

    def clear_image(self):
        self.pending_image = None
        self.attachment.pack_forget()
        self.attachment.configure(image="")
        self.attachment.photo = None
        self.entry.focus_set()

    def paste(self):
        image = clipboard_image(self.tk)
        if image is not None:
            self.attach_image(image)
            return
        try:
            clip = self.tk.clipboard_get()
        except tk.TclError:
            return
        self.entry.edit_separator()
        if self.entry.tag_ranges("sel"):
            self.entry.delete("sel.first", "sel.last")
        self.entry.insert("insert", clip)
        self.entry.edit_separator()

    def tab(self, step):
        if self.query is not None:
            return self.choose() if step > 0 else self.step(-1)
        (word, cur), c = self.word(), self.cycle
        if c and c[:2] == (self.typed(), cur):
            hits, start, i = c[2], c[3], (c[4] + step) % len(c[2])
        else:
            if word.startswith("@"):
                hits = ["@" + n for n in emotes.matches(word[1:], self.agents)]
            else:
                hits = emotes.matches(word, self.emotes.codes)
            if not hits:
                return "break"
            start, i = cur - len(word), 0 if step > 0 else len(hits) - 1
        self.replace(start, cur, hits[i] + " ")
        self.cycle = (self.typed(), start + len(hits[i]) + 1, hits, start, i)
        return "break"

    def suggest(self):
        word = self.word()[0]
        at = self.cfg["at_popup"] and re.fullmatch(r"@(\w*)", word)
        colon = self.cfg["emote_popup"] and re.fullmatch(r":(\w{2,})", word)
        if at:
            query, hits = word, at_hits(at[1], reversed(self.agents))
        else:
            query = colon[1] if colon else None
            hits = emotes.matches(query, self.emotes.codes, inner=True, cap=POP_CAP) if colon else []
        if not hits:
            self.close_popup()
        elif query != self.query:
            self.query, self.hits, self.picked = query, hits, 0
            self.fill()
            log(f"popup query={query} shown={len(hits)} top={','.join(hits[:3])}")

    def fill(self):
        p, z = self.pop, self.size / BASE_PT
        pad, img = round(4 * z), round(32 * z)
        p.configure(state="normal", tabs=(round(img * 1.25) + 3 * pad,))
        p.delete("1.0", "end")
        agents = self.hits[0].startswith("@")
        for i, code in enumerate(self.hits):
            tags = (f"r{i % 2}", f"p{i}")
            if agents:
                self.agent_row(code[1:], tags, z)
            else:
                p.image_create("end", image=self.emotes.pop(code), align="center", padx=pad)
            p.insert("end", "\t" + code + "\n", tags + (("c:" + code[1:],) if agents else ()))
            for tag in tags:
                p.tag_add(tag, f"{i + 1}.0", f"{i + 1}.end")
            p.tag_bind(f"p{i}", "<Enter>", lambda _e, i=i: p.tag_add("hover", f"{i + 1}.0", f"{i + 1}.end+1c"))
            p.tag_bind(f"p{i}", "<Leave>", lambda _e: p.tag_remove("hover", "1.0", "end"))
            p.tag_bind(f"p{i}", "<Button-1>", lambda _e, i=i: self.choose(i))
        # the last row ends on the widget's own newline, so no blank line trails it
        p.delete("end-2c")
        for tag in tags:
            p.tag_add(tag, "end-1c")
        for i, bg in enumerate((ROW, ALT)):
            p.tag_configure(f"r{i}", background=bg, lmargincolor=bg, lmargin1=round(3 * z), spacing1=pad, spacing3=pad)
        p.tag_raise("hover")
        p.tag_raise("pick")
        p.configure(state="disabled")
        self.pick(self.picked)
        content = max(round(18 * z), self.bold.metrics("linespace")) if agents else img
        line = max(content, self.font.metrics("linespace")) + 2 * pad
        if len(self.hits) > POP_ROWS:
            self.popbar.pack(side="right", fill="y", before=self.pop)
        else:
            self.popbar.pack_forget()
        self.popbox.place(in_=self.box, x=-1, y=-4, rely=0, relwidth=1, width=2, anchor="sw",
                          height=min(len(self.hits), POP_ROWS) * line + 2)

    def agent_row(self, name, tags, z):
        # the badges like in chat, or a dot in the agent's colour when none loaded
        photos = [ph for ph in map(self.emotes.badge, emotes.badges_for(name, self.cfg)) if ph]
        for photo in photos:
            self.pop.image_create("end", image=photo, align="center", padx=round(2 * z))
        if not photos:
            self.pop.insert("end", " \u25cf", tags + ("c:" + name,))
        self.pop.tag_configure("c:" + name, foreground=self.colour(name), font=self.bold)

    def pick(self, i):
        self.picked = i
        self.pop.tag_remove("pick", "1.0", "end")
        self.pop.tag_add("pick", f"{i + 1}.0", f"{i + 1}.end+1c")
        self.pop.see(f"{i + 1}.0")

    def step(self, d):
        if self.query is None:
            return None
        self.pick((self.picked + d) % len(self.hits))
        return "break"

    def choose(self, i=None):
        code = self.hits[self.picked if i is None else i]
        word, cur = self.word()
        self.replace(cur - len(word), cur, code + " ")
        self.close_popup()
        self.entry.focus_set()
        return "break"

    def close_popup(self):
        if self.query is not None:
            self.popbox.place_forget()
            self.query, self.hits = None, []
            log("popup closed")
        return "break"

    def copy(self, _event):
        if not self.text.tag_ranges("sel"):
            return None
        self.tk.clipboard_clear()
        self.tk.clipboard_append(self.selected())
        return "break"

    def selected(self):
        # emotes and emoji copy as the text they replaced
        em = self.emotes
        names = {str(em.photos[k]): k[0][6:] if k[0].startswith("emoji:") else " ".join(k)
                 for k in em.tags if k in em.photos}
        return "".join(v if kind == "text" else names.get(v.split("#")[0], "")
                       for kind, v, _ in self.text.dump("sel.first", "sel.last", text=True, image=True))

    def show_hint(self):
        if self.typed():
            self.hint.place_forget()
        else:
            self.hint.place(x=8, rely=0.5, anchor="w")

    def restyle(self):
        z = self.size / BASE_PT
        self.font.configure(size=self.size)
        self.bold.configure(size=self.size)
        self.small_mono.configure(size=self.size - 2)
        pad, gap = round(8 * z), round(4 * z)
        for i, (bg, mention, own) in enumerate(zip((ROW, ALT), MENTION, OWN)):
            for name, colour in ((f"row{i}", bg), (f"mention{i}", mention), (f"own{i}", own)):
                self.text.tag_configure(name, background=colour, lmargincolor=colour, rmargincolor=colour,
                                        lmargin1=pad, lmargin2=pad, rmargin=pad, spacing1=gap, spacing3=gap)
        # row tags would paint over code spans and the selection
        self.text.tag_raise("code")
        for kind in CHIP_FG:
            self.text.tag_raise("sh:" + kind)
        for kind in SYNTAX_FG:
            self.text.tag_raise("s:" + kind)
        self.text.tag_raise("sel")

    def zoom(self, step):
        self.size = self.base if step == 0 else max(6, min(48, self.size + step))
        self.restyle()
        self.emotes.rezoom()
        if self.query is not None:
            self.fill()
        self.fit()
        self.stick()
        log(f"zoom size={self.size} line={self.font.metrics('linespace')}")

    def options(self):
        if self.dialog and self.dialog.win.winfo_exists():
            self.dialog.win.deiconify()
            self.dialog.win.lift()
            self.dialog.list.focus_force()
            log("options raised")
            return
        log("options open")
        self.dialog = Options(self)

    def find_update(self):
        try:
            update.prune(update.HOME)
            self.results.put(update.cached(settings.path().parent / "update.json"))
        except (update.Refused, OSError, ValueError, KeyError, TypeError) as e:
            self.results.put(e)

    def offer_update(self):
        try:
            got = self.results.get_nowait()
        except queue.Empty:
            self.tk.after(500, self.offer_update)
            return
        if isinstance(got, Exception):
            log(f"update check failed err={type(got).__name__}: {got}")
        elif update.newer(got):
            self.offered = got
            self.update_button.configure(text=f"update {got['version']}")
            self.update_button.pack(side="right", padx=(0, 6), before=self.box)
            log(f"update available version={got['version']} current={update.current()}")
        else:
            log(f"update none latest={got['version']} current={update.current()}")

    def install_update(self):
        if not self.offered or self.updating:
            return
        self.updating = True
        self.update_button.configure(text="updating...")
        log(f"update start version={self.offered['version']} dir={update.HOME}")

        def job(release):
            try:
                self.results.put(update.apply(release))
            except (update.Refused, OSError, ValueError, KeyError, TypeError) as e:
                self.results.put(e)
        threading.Thread(target=job, args=(self.offered,), daemon=True).start()
        self.tk.after(200, self.finish_update)

    def finish_update(self):
        try:
            got = self.results.get_nowait()
        except queue.Empty:
            self.tk.after(200, self.finish_update)
            return
        version = self.offered["version"]
        if isinstance(got, Exception):
            self.updating = False
            self.update_button.configure(text=f"update {version} failed, retry")
            log(f"update failed version={version} err={type(got).__name__}: {got}")
            return
        log(f"update installed version={version} files={got} dir={update.HOME}")
        if not update.FROZEN:
            self.reload("update")
            return
        # a frozen window cannot reload its own exe, so a fresh one takes over the room
        hours = max(0.1, (self.deadline - time.monotonic()) / 3600)
        lib.spawn([str(update.HOME / "swarm.exe"), "start", "--room", self.room, "--max-hours", f"{hours:.2f}",
                   "--font-size", str(self.a.font_size)], 60, cwd=str(self.project or Path.home()))
        self.tk.after(1000, self.tk.destroy)

    def toggle_pin(self):
        self.tk.attributes("-topmost", self.pin.get())
        log(f"pin {'on' if self.pin.get() else 'off'}")

    def watch(self):
        # hot reload: a changed source file settles for a second, then must compile before we reload
        now = sources()
        if now != self.mtimes:
            if now == self.pending:
                changed = [f.name for f in now if now[f] != self.mtimes.get(f)]
                self.mtimes = now
                self.reload(changed[0] if changed else "?")
            self.pending = now
        else:
            self.pending = None
        self.tk.after(1000, self.watch)

    def reload(self, why):
        code = {}
        for f in sources():
            try:
                code[f] = compile(f.read_bytes(), str(f), "exec")
            except (SyntaxError, ValueError, OSError) as e:
                log(f"reload refused file={f.name} err={type(e).__name__}: {e}")
                return
        self.tk.after_idle(self.swap, why, code)

    def swap(self, why, code):
        a = argparse.Namespace(**{**vars(self.a), "pin": self.pin.get()})
        draft, cursor = self.typed(), self.entry.index("insert")
        previous = {f.stem: sys.modules.get(f.stem) for f in code}
        candidate = None
        try:
            # separate namespaces keep the previous build usable after a failed edit
            for f, body in code.items():
                spec = importlib.util.spec_from_file_location(f.stem, f)
                module = importlib.util.module_from_spec(spec)
                sys.modules[f.stem] = module
                exec(body, vars(module))
            cls = sys.modules["chat"].Chat if code else type(self)
            candidate = cls.__new__(cls)
            self.teardown(self.tk)
            cls.__init__(candidate, a, self.tk, self.size, self.deadline)
        except Exception as e:
            for name, old in previous.items():
                if old is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = old
            log(f"reload refused file={why} err={type(e).__name__}: {e}")
            if candidate is None:
                return
            Chat.teardown(candidate, self.tk)
            candidate = type(self)(a, self.tk, self.size, self.deadline)
        else:
            log(f"reloaded file={why} pid={os.getpid()} mode=inplace threads={threading.active_count()}")
        if self.pending_image is not None:
            candidate.attach_image(self.pending_image)
        if draft:
            candidate.entry.insert("1.0", draft)
            candidate.entry.mark_set("insert", cursor)
            candidate.entry.edit_reset()
        self.tk.after_idle(freed, weakref.ref(self))

    def teardown(self, root):
        for job in root.tk.splitlist(root.tk.call("after", "info")):
            root.after_cancel(job)
        for unbind, seq, command in getattr(self, "globals", ()):
            unbind(seq)
            root.deletecommand(command)
        for w in root.winfo_children():
            w.destroy()
        for worker in ("emotes", "lookups"):
            service = getattr(self, worker, None)
            if service:
                service.stop()

    def hook(self, seq, fn, every=True):
        bind, unbind = (self.tk.bind_all, self.tk.unbind_all) if every else (self.tk.bind, self.tk.unbind)
        self.globals.append((unbind, seq, bind(seq, fn)))

    def retitle(self):
        n = len(self.agents)
        self.tk.title(f"swarm: {self.room} ({n} agent{'' if n == 1 else 's'})")

    def colour(self, name):
        if name in FIXED:
            colour = FIXED[name]
        elif name in self.colours:
            return self.colours[name]
        else:
            used = set(self.colours.values())
            i = sum(map(ord, name)) % len(PALETTE)
            for k in range(len(PALETTE)):
                if PALETTE[(i + k) % len(PALETTE)] not in used:
                    i = (i + k) % len(PALETTE)
                    break
            colour = PALETTE[i]
        if name not in self.colours:
            log(f"colour name={name} colour={colour} mentions={len(self.text.tag_ranges('n:' + name)) // 2}")
        self.colours[name] = colour
        self.text.tag_configure("n:" + name, foreground=colour, font=self.bold)
        return colour

    def say(self, text):
        # @names take the sender's colour once that name is known, like chatterino mentions
        refs = self.lookups and self.cfg["code_hover"]
        style = self.cfg["code_style"]
        urls = [m.span() for m in hover.URL.finditer(text)]
        last, out = 0, []
        for m in SPLIT.finditer(text):
            if any(a <= m.start() < b for a, b in urls):
                continue
            if m[1]:
                tags = ("at", "n:" + lib.ident(m[1][1:]))
            elif m[2] or (refs and m[0] in self.names):
                token = m[0]
                bare = hover.bare_refs(token)[0][2] if m[2] else None
                tags = ()
                if style and bare and bare[0] == "file" and hover.is_file_like(bare[1]):
                    tags += ("sh:path",)
                if refs and (m[2] or token in self.names):
                    got = [bare] if bare else []
                    got += [hover.name_ref(token)] if token in self.names else []
                    found = self.lookups.request(token, got)
                    tags += ("ref",) + (("linked",) if found else ())
                    if style and found and found[0] == "file" and "sh:path" not in tags:
                        tags += ("sh:path",)
                if not tags:
                    continue
            else:
                continue
            out += [(text[last:m.start()], ()), (m[0], tags)]
            last = m.end()
        return out + [(text[last:], ())]

    def show(self, m):
        who, to = m["from"], m.get("to")
        self.colour(who)
        if to:
            self.colour(to)
        if who not in FIXED:
            # kept in speaking order, latest last
            self.agents[who] = self.agents.pop(who, None)
        t, parity = self.text, self.rows % 2
        self.rows += 1
        self.starts.append(int(t.index("end-1c").split(".")[0]))
        hot = to == lib.BOSS or lib.BOSS_AT.search(m["text"])
        row = (f"own{parity}" if who == lib.BOSS else f"mention{parity}" if hot else f"row{parity}",)
        t.configure(state="normal")
        t.insert("end", clock(m["ts"]), ("time",) + row)
        if m.get("type") == "end" or who == lib.SYSTEM:
            t.insert("end", m["text"], ("note",) + row)
        else:
            text = lib.addressed(m)
            self.badges(who, row)
            t.insert("end", f"{lib.label(who)}:", ("n:" + who,) + row)
            t.insert("end", " ", row)
            self.emit(self.pieces(text), row)
            if m.get("type") == "image":
                self.picture(m, row)
            log(f"shown {lib.label(who)}: {text}")
        t.insert("end", "\n", row)
        t.configure(state="disabled")

    def badges(self, who, row):
        gap = round(3 * self.size / BASE_PT)
        for name in emotes.badges_for(who, self.cfg):
            photo = self.emotes.badge(name)
            if photo:
                self.text.image_create("end", image=photo, align=INLINE, padx=gap)
                self.text.tag_add(row[0], "end-2c")

    def drop_images(self, photo, text=None):
        t = self.text
        hits = [i for _, name, i in t.dump("1.0", "end", image=True) if name.split("#")[0] == str(photo)]
        t.configure(state="normal")
        for i in reversed(hits):
            tags = tuple(n for n in t.tag_names(i) if n.startswith(("row", "mention", "own")))
            t.delete(i)
            if text:
                t.insert(i, text, tags + ("note",))
        t.configure(state="disabled")
        return len(hits)

    def picture(self, m, row):
        path = m["image"]
        self.text.insert("end", "\n", row)
        photo = self.emotes.thumb(path, m["ts"])
        if photo is None:
            self.text.insert("end", f"[image missing: {path}]", row + ("note",))
            return
        tag = f"open{self.rows}"
        self.pictures[tag] = path
        self.text.image_create("end", image=photo, align="bottom")
        self.text.tag_add(row[0], "end-2c")
        self.text.tag_add(tag, "end-2c")
        self.text.tag_bind(tag, "<Button-1>",
                           lambda _e: (self.hover.hide("click"), self.open(path, parent=window_id(self.tk))))

    def open(self, path, portal=True, parent=""):
        opener = os.environ.get("SWARM_OPEN", "startfile" if lib.WINDOWS else "open" if lib.MACOS else "xdg-open")
        if portal and opener == "xdg-open" and "://" not in path:
            threading.Thread(target=self.hand_over, args=(path, parent), daemon=True).start()
            return
        if opener == "startfile":
            os.startfile(path)
        else:
            lib.spawn([opener, path], 600, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log(f"open path={path} with={opener}")

    def clicked(self, e):
        t = self.text
        token = t.get(*t.tag_prevrange("ref", f"{t.index(f'@{e.x},{e.y}')}+1c"))
        kind, *_, target = self.lookups.found.get(token) or (None, None)
        if kind in ("file", "def") and self.cfg["click_files"]:
            job, args = self.reveal, (target, window_id(self.tk))
        elif kind == "commit" and self.cfg["click_commits"]:
            job, args = self.browse, (target,)
        else:
            return
        self.hover.hide("click")
        threading.Thread(target=job, args=args, daemon=True).start()

    def hand_over(self, path, parent):
        if self.portal("OpenFile", path, parent):
            self.open(path, portal=False)

    def portal(self, method, path, parent=""):
        # the call as xdg-open makes it, the portal takes over once it hands back a request
        try:
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
            try:
                proc = lib.spawn(["gdbus", "call", "--session", "--dest", "org.freedesktop.portal.Desktop",
                                  "--object-path", "/org/freedesktop/portal/desktop", "--method",
                                  f"org.freedesktop.portal.OpenURI.{method}", "--timeout", "5", parent, str(fd), "{}"],
                                 10, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, pass_fds=(fd,))
                why = proc.communicate(timeout=15)[1].strip()
                code = proc.returncode
            finally:
                os.close(fd)
        except (OSError, subprocess.TimeoutExpired) as e:
            code, why = type(e).__name__, str(e)
        log(f"open kind=portal method={method} path={path} code={code}" + (f" why={why}" if code else ""))
        return code

    def reveal(self, path, parent=""):
        # the portal or the file manager selects the file, its folder opens when that fails
        portal = not (lib.WINDOWS or lib.MACOS or "SWARM_OPEN" in os.environ)
        if portal and self.portal("OpenDirectory", path, parent) == 0:
            return
        if lib.WINDOWS:
            argv = ["powershell", "-NoProfile", "-NonInteractive", "-Command", EXPLORER_SELECT]
        elif lib.MACOS:
            argv = ["open", "-R", str(path)]
        else:
            fm = "org.freedesktop.FileManager1"
            argv = ["gdbus", "call", "--session", "--dest", fm, "--object-path", "/org/freedesktop/FileManager1",
                    "--method", fm + ".ShowItems", f"['{path.as_uri()}']", ""]
        err = ""
        try:
            if lib.WINDOWS:
                # a detached powershell exits 0 without running the script
                env = dict(os.environ, SWARM_REVEAL_DIR=str(path.parent), SWARM_REVEAL_NAME=path.name)
                r = subprocess.run([os.environ.get("SWARM_OPEN", argv[0]), *argv[1:]], env=env,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
                code, err = r.returncode, " ".join(r.stderr.split())[-200:]
            else:
                code = lib.spawn([os.environ.get("SWARM_OPEN", argv[0]), *argv[1:]], 10, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL).wait(15)
        except (OSError, subprocess.TimeoutExpired) as e:
            code = type(e).__name__
        log(f"open kind=file path={path} with={argv[0]} code={code}" + (f" err={err!r}" if err else ""))
        # 3 means explorer already shows the folder
        if code and not (lib.WINDOWS and code == 3):
            self.open(str(path.parent), parent=parent)

    def browse(self, sha):
        # the github page once origin has the commit, otherwise the commit as text from the room dir
        url = hover.commit_url((hover.git(self.project, "remote", "get-url", "origin") or "").strip(), sha)
        if url and hover.on_origin(self.project, sha):
            log(f"open kind=commit sha={sha} url={url}")
            self.open(url)
            return
        path = self.dir / f"commit-{sha[:7]}.patch"
        path.write_text(hover.patch(self.project, sha))
        log(f"open kind=commit sha={sha} why={'not on origin' if url else 'no github origin'} file={path}")
        self.open(str(path))

    def pieces(self, text):
        # a message body as (text or image, tags), shared by chat rows and the mention hover
        spans = split_spans(text) if self.cfg["code_style"] else [(text, False, None)]
        on = self.lookups and self.cfg["code_hover"]
        plain_text = " ".join(part for part, is_code, _ in spans if not is_code)
        self.names = hover.bare_names(plain_text, self.emotes.codes, self.cfg["bare_names"]) if on else []
        out = []
        for part, is_code, lang in spans:
            out += self.code(part, lang) if is_code else self.plain(part)
        return [p for p in out if p[0] != ""]

    def emit(self, pieces, row):
        for piece, tags in pieces:
            if isinstance(piece, str):
                self.text.insert("end", piece, row + tags)
            else:
                self.text.image_create("end", image=piece, align=INLINE)
                self.text.tag_add(row[0], "end-2c")

    def code(self, part, lang=None):
        cands = hover.candidates(part)
        refs = cands if self.lookups and self.cfg["code_hover"] else []
        if refs:
            self.lookups.request(part, refs)
        tags = ("code",) + (("ref",) if refs else ())
        if hover.URL.fullmatch(part):
            return [(part, tags)]
        if lang in (None, "sh", "bash", "zsh", "fish"):
            pieces = hover.shell(part)
            if pieces is not None:
                return [(piece, tags + (("sh:" + kind,) if kind else ())) for piece, kind in pieces]
        if lang is None and cands and cands[0][0] in ("file", "commit"):
            return [(part, tags)]
        eff_lang = lang or hover.detect_lang(part)
        pieces = hover.syntax(part, lang=eff_lang)
        return [(piece, tags + (("s:" + kind,) if kind else ())) for piece, kind in pieces]

    def linked(self, token):
        got = self.lookups.found.get(token)
        add_path = self.cfg["code_style"] and got and got[0] == "file"
        ranges = self.text.tag_ranges("ref")
        for a, b in zip(ranges[::2], ranges[1::2]):
            if self.text.get(a, b) == token and "code" not in self.text.tag_names(a):
                self.text.tag_add("linked", a, b)
                if add_path:
                    self.text.tag_add("sh:path", a, b)

    def under(self, e):
        t = self.text
        i = t.index(f"@{e.x},{e.y}")
        box = t.bbox(i)
        return i, t.tag_names(i) if box and box[0] <= e.x < box[0] + box[2] and box[1] <= e.y < box[1] + box[3] else ()

    def speaker(self, tags):
        # the name a row starts with, a mention or your own line is not one
        who = next((n[2:] for n in tags if n.startswith("n:")), None)
        return None if "at" in tags or who == lib.BOSS else who

    def named(self, e):
        # a drag that selects text starting on a name is not a click
        who = self.speaker(self.under(e)[1])
        if not who or self.text.tag_ranges("sel"):
            return
        before = self.entry.get("1.0", "insert")
        self.entry.insert("insert", f"{' ' if before and not before[-1].isspace() else ''}@{lib.label(who)} ")
        self.entry.focus_set()
        log(f"click name={lib.label(who)}")

    def hovered(self, e):
        t = self.text
        i, tags = self.under(e)
        pic = [n for n in tags if n.startswith("open")]
        key = None
        if pic and self.cfg["image_hover"]:
            key = ("image", self.pictures[pic[0]])
        elif "at" in tags and self.cfg["mention_hover"]:
            a, b = t.tag_prevrange("at", f"{i}+1c")
            key = ("mention", bisect.bisect_right(self.starts, int(a.split(".")[0])) - 1, lib.ident(t.get(a, b)[1:]))
        elif "ref" in tags and self.cfg["code_hover"]:
            key = ("code", t.get(*t.tag_prevrange("ref", f"{i}+1c")))
        if key:
            self.hover.over(key, e.x_root, e.y_root)
        else:
            self.hover.hide("off")
        self.point("image" if pic else key[0] if key and self.target(key) else "name" if self.speaker(tags) else "none")

    def target(self, key):
        # hand only over what shows something, an unknown ref or a mention with nothing earlier stays text
        if key[0] == "mention":
            return hover.replied(self.history, key[1], key[2]) is not None
        return key[0] == "image" or bool(self.lookups.found.get(key[1]))

    def point(self, kind):
        value = "xterm" if kind == "none" else "hand2"
        if self.text.cget("cursor") != value:
            self.text.configure(cursor=value)
            log(f"cursor kind={kind} value={value}")

    def content(self, key):
        # what the hover frame shows for key, None while it is loading or when there is nothing
        if key[0] == "image":
            off = 2 * 16
            w = min(self.cfg["image_hover_max"], self.tk.winfo_screenwidth() - off)
            h = min(self.cfg["image_hover_max"], self.tk.winfo_screenheight() - off)
            photo = self.emotes.full(key[1], w, h)
            return photo and ("image", photo, f"path={key[1]} size={photo.width()}x{photo.height()}")
        if key[0] == "mention":
            m = hover.replied(self.history, key[1], key[2])
            if not m:
                return None
            who, text = lib.label(m["from"]), lib.addressed(m)
            self.colour(m["from"])
            row = [(clock(m["ts"]), ("dim",)), (f"{who}:", ("n:" + m["from"],)), (" ", ())] + self.pieces(text)
            self.dress(row)
            zero, tall = self.font.measure("0"), self.font.metrics("linespace")
            # no wider than the chat text, its margins and the frame's own padding and border taken off
            room = self.text.winfo_width() - 2 * round(8 * self.size / BASE_PT) - 2 * 8 - 2
            lines = hover.wrap(row, self.measure, min(MENTION_WRAP * zero, room))
            cols = -(-max(sum(self.measure(p, tags) for p, tags in line) for line in lines) // zero)
            # the name face and inline images may be taller than the body text
            name_height = self.bold.metrics("linespace")
            pixels = 0
            for line in lines:
                height = tall
                for piece, tags in line:
                    if not isinstance(piece, str):
                        height = max(height, piece.height())
                    elif any(tag.startswith("n:") for tag in tags):
                        height = max(height, name_height)
                pixels += height
            rows = -(-pixels // tall)
            return "mention", (lines, self.font, cols, rows), f"name={key[2]} reply={who}: {text}"
        got = self.lookups.found.get(key[1])
        if not got:
            return None
        kind, title, rows, _ = got
        gutter = max(len(g) for g, _, _ in rows) if rows else 0
        # never wider than the screen, the frame and its padding included
        room = (self.tk.winfo_screenwidth() - 2 * 16 - 20) // self.small_mono.measure("0")
        cols = min(CODE_WRAP, room, max([len(title)] + [gutter + 2 * bool(gutter) + len(line) for _, line, _ in rows]))
        lines = [[(hover.clip(title, cols), ("dim",))]]
        limit = cols - gutter - 2 * bool(gutter)
        filename = title.rsplit(":", 1)[0] if kind in ("file", "def") else None
        highlighted = ([hover.stat(hover.clip(line, limit)) for _, line, _ in rows]
                       if kind == "commit" else
                       [hover.clip_segments(segs, limit)
                        for segs in hover.syntax_lines([line for _, line, _ in rows], filename=filename)])
        for (g, _line, hot), colours in zip(rows, highlighted):
            lines.append([(g.rjust(gutter) + "  " if gutter else "", ("dim",))] +
                         [(piece, ("hot",) * hot + (("s:" + c,) if c else ())) for piece, c in colours])
        info = f"ref={key[1]} kind={kind} title={title} lines={len(rows)} font={self.small_mono.cget('size')}"
        return "code", (lines, self.small_mono, cols, len(lines)), info

    def measure(self, piece, tags):
        if not isinstance(piece, str):
            return piece.width()
        font = self.small_mono if "code" in tags else self.bold if any(t.startswith("n:") for t in tags) else self.font
        return font.measure(piece)

    def dress(self, row):
        # the hover text gets the chat's tags for code chips and names
        t = self.hover.text
        t.tag_configure("code", foreground=CODE, font=self.small_mono)
        for kind, colour in CHIP_FG.items():
            t.tag_configure("sh:" + kind, foreground=colour)
            t.tag_raise("sh:" + kind)
        for kind, colour in SYNTAX_FG.items():
            t.tag_configure("s:" + kind, foreground=colour)
            t.tag_raise("s:" + kind)
        for _, tags in row:
            for name in (n[2:] for n in tags if n.startswith("n:")):
                if name in self.colours:
                    t.tag_configure("n:" + name, foreground=self.colours[name], font=self.bold)

    def unfocused(self):
        if self.tk.focus_get() is None:
            self.hover.hide("focus")

    def plain(self, text):
        out = []
        for piece, key in emotes.group(text, self.emotes.codes):
            if key:
                out.append(self.inline(piece, key))
                continue
            for part, hit in emotes.emoji_split(piece) if self.cfg["emoji_images"] else [(piece, False)]:
                out += [self.inline(part, ("emoji:" + part,))] if hit else self.say(part)
        return out

    def inline(self, piece, key):
        em = self.emotes
        if key in em.photos:
            em.use(key)
            return em.photos[key], ()
        return piece, (em.tag(key),)

    def swap_in(self, tag, photo):
        t = self.text
        t.configure(state="normal")
        ranges = t.tag_ranges(tag)
        for a, b in reversed(list(zip(ranges[::2], ranges[1::2]))):
            keep = [n for n in t.tag_names(a) if n != tag]
            t.delete(a, b)
            t.image_create(a, image=photo, align=INLINE)
            for n in keep:
                t.tag_add(n, a)
        t.configure(state="disabled")

    def scrolled(self, *args):
        self.hover.hide("scroll")
        self.text.yview(*args)
        self.update_follow()

    def update_follow(self):
        # only the user's own scrolling decides whether we keep following new lines
        self.follow = self.text.yview()[1] >= 0.999

    def stick(self):
        if self.follow and self.text.yview()[1] < 0.999:
            self.text.yview_moveto(1.0)

    def rebuild(self):
        # new emote codes arrived, so lay out the history again
        self.hover.hide("rebuild")
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.rows, self.starts = 0, []
        for m in self.history:
            self.show(m)
        self.stick()
        log(f"rebuild messages={len(self.history)} emotes={len(self.emotes.codes)}")

    def painted(self):
        if not os.environ.get("SWARM_TEST_PAINT"):
            return
        # empty badge placeholders change the hit targets when their images arrive
        if any(k[0].startswith("badge:") and k not in self.emotes.frames and k not in self.emotes.failed
               for k in self.emotes.urls):
            return
        self.tk.update_idletasks()
        log(f"painted messages={len(self.history)}")

    def animate(self):
        self.emotes.animate()
        if self.lookups and self.lookups.drain():
            self.painted()
        self.tk.after(20, self.animate)

    def claims(self):
        # owners in the claims file get their colour before they post
        f = self.dir / "claims.json"
        try:
            stamp = f.stat().st_mtime_ns
            if stamp != self.claimed:
                self.claimed = stamp
                for who in sorted(set(json.loads(f.read_text()).values())):
                    self.colour(who)
        except (OSError, ValueError):
            pass

    def tick(self):
        drained = self.emotes.drain()
        self.claims()
        msgs, self.offset = lib.read_from(self.dir / "chat.jsonl", self.offset)
        for m in msgs:
            self.arrive(m)
        self.replayed = True
        if msgs:
            self.retitle()
        if any(m.get("type") == "end" for m in msgs):
            self.entry.configure(state="disabled")
            self.tk.after(4000, self.tk.destroy)
            return
        self.stick()
        if drained or msgs:
            self.painted()
        # tests and tools sync on this, after a reload tk parks focus on the bare window for a moment
        if not self.ready and self.tk.winfo_viewable() and self.holder() != "window":
            self.ready = True
            log(f"ready messages={len(self.history)} focus={self.holder()}")
        self.tk.after(self.poll, self.tick)

    def holder(self):
        w = self.tk.focus_get()
        return "none" if w is None else "input" if w is self.entry else "window" if w is self.tk else "other"

    def arrive(self, m):
        # history replays at once, the boss and the room's own notices never wait
        now, cfg = time.monotonic(), self.cfg
        if not self.replayed or not cfg["chat_delay"] or m["from"] in (lib.BOSS, lib.SYSTEM) or m.get("type") == "end":
            self.release(float("inf"))
            self.display(m)
            self.last = now
            return
        lo = cfg["chat_delay_min_ms"] / 1000
        t = show_at(now, len(m["text"]), self.last, self.rng, lo, max(lo, cfg["chat_delay_max_ms"] / 1000))
        self.last = t
        self.waiting.append((t, m))
        log(f"delay from={lib.label(m['from'])} ms={(t - now) * 1000:.0f} waiting={len(self.waiting)}")
        self.tk.after(int((t - now) * 1000) + 1, self.release)

    def release(self, until=None):
        until = time.monotonic() if until is None else until
        did = False
        while self.waiting and self.waiting[0][0] <= until:
            self.display(self.waiting.pop(0)[1])
            self.retitle()
            self.stick()
            did = True
        if did and until != float("inf"):
            self.painted()

    def display(self, m):
        self.history.append(m)
        self.show(m)

    def send(self, _event):
        if self.query is not None:
            return self.choose()
        text = self.typed().strip()
        if text or self.pending_image is not None:
            path = None
            try:
                if self.pending_image is not None:
                    with tempfile.NamedTemporaryFile(dir=self.dir, suffix=".png", delete=False) as file:
                        path = Path(file.name)
                        self.pending_image.save(file, "PNG")
                lib.post(self.room, lib.BOSS, text, image=path)
            except OSError as exc:
                if path:
                    path.unlink(missing_ok=True)
                messagebox.showerror("Cannot send message", str(exc), parent=self.tk)
                return "break"
            if path:
                self.clear_image()
            self.entry.delete("1.0", "end")
            self.entry.edit_reset()
        return "break"


def sources():
    here = Path(__file__).resolve().parent
    out = {}
    if getattr(sys, "frozen", False):
        return out
    # each module after the ones it imports, so import time code sees the new versions
    for name in ("emotes.py", "settings.py", "swarmlib.py", "hover.py", "update.py", "chat.py"):
        try:
            out[here / name] = (here / name).stat().st_mtime_ns
        except OSError:
            out[here / name] = None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--room", required=True)
    ap.add_argument("--max-hours", type=float, default=6)
    ap.add_argument("--poll-ms", type=int, default=_env_ms("SWARM_POLL_MS"))
    ap.add_argument("--font-size", type=int, default=16)
    ap.add_argument("--geometry")
    ap.add_argument("--pin", action="store_true")
    a = ap.parse_args()
    os.environ["SWARM_ROOT"] = str(Path(a.dir).parent)
    Chat(a).tk.mainloop()


if __name__ == "__main__":
    main()
