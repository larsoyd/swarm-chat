import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from collections import OrderedDict
from functools import cache
from itertools import islice
from pathlib import Path

# who wears which twitch badge, callsigns not listed get none
JOB_BADGES = {
    "boss": ["broadcaster"],
    "manager": ["moderator"],
    "pixel": ["artist"],
    "scout": ["partner"],
    "ferris": ["turbo"],
    "otter": ["turbo"],
}
# robot badge for every bot, others get default, boss is only worn by choice
CLANKERS = ["default", "manager", "pixel", "scout", "ferris", "otter", "rivet", "bolt", "boss"]
BADGE_DIR = Path(__file__).resolve().parent / "badges"
TTL = 24 * 3600
UA = "swarm-chat"
TWITCH_CDN = "https://static-cdn.jtvnw.net/emoticons/v2/{}/default/dark/2.0"
# bttv flags no overlays in its api, these globals are the zero width ones
BTTV_ZERO_WIDTH = {"SoSnowy", "IceCold", "SantaHat", "TopHat", "ReinDeer", "CandyCane", "cvMask", "cvHazmat"}
TWITCH = {
    ":)": 1, ":(": 2, ":D": 3, ">(": 4, ":z": 5, "o_O": 6, "B)": 7, ":o": 8, "<3": 9, ":\\": 10, ";)": 11,
    ":P": 12, ";P": 13, "R)": 14,
    "Kappa": 25, "LUL": 425618, "PogChamp": 305954156, "Kreygasm": 41, "4Head": 354, "ResidentSleeper": 245,
    "NotLikeThis": 58765, "SeemsGood": 64138, "Jebaited": 114836, "WutFace": 28087, "DansGame": 33,
    "SwiftRage": 34, "PJSalt": 36, "FailFish": 360, "HeyGuys": 30259, "VoHiYo": 81274, "CoolCat": 58127,
    "BabyRage": 22639, "MrDestructoid": 28, "BloodTrail": 69, "TriHard": 120232, "CoolStoryBob": 123171,
    "KappaPride": 55338, "BOP": 301428702, "PogBones": "emotesv2_30050f4353aa4322b25b6b044703e5d1",
    "SMOrc": 52, "MingLee": 68856, "TheIlluminati": 145315, "KomodoHype": 81273, "OpieOP": 100590,
    "EleGiggle": 4339, "CurseLit": 116625, "GlitchCat": 304486301, "FrankerZ": 65, "OSFrog": 81248,
    "HotPokket": 357, "CorgiDerp": 49106, "DinoDance": "emotesv2_dcd06b30a5c24f6eb871e8f5edbd44f7",
    "PopNemo": "emotesv2_d67dee6d955642ecab8282b8ef7bbe24", "GivePLZ": 112291, "TakeNRG": 112292,
    "ThankEgg": 160392, "StinkyCheese": 90076, "BrokeBack": 4057, "Kappu": 160397,
}
# popular channel emotes the bots like, fetched like globals
EXTRA = {"catJAM": ["https://cdn.7tv.app/emote/01F6MQ33FG000FFJ97ZB8MWV52/2x.webp", False],
         "OMEGALUL": ["https://cdn.frankerfacez.com/emote/128054/2", False],
         "KEKW": ["https://cdn.frankerfacez.com/emote/381875/2", False],
         "PogU": ["https://cdn.frankerfacez.com/emote/422810/2", False],
         "Sadge": ["https://cdn.frankerfacez.com/emote/425196/2", False],
         "monkaW": ["https://cdn.frankerfacez.com/emote/214681/2", False],
         "PepeHands": ["https://cdn.frankerfacez.com/emote/231552/2", False],
         "Pepega": ["https://cdn.frankerfacez.com/emote/243789/2", False],
         "5Head": ["https://cdn.frankerfacez.com/emote/239504/2", False],
         "LULW": ["https://cdn.frankerfacez.com/emote/139407/2", False],
         "monkaHmm": ["https://cdn.frankerfacez.com/emote/240746/2", False],
         "PepeLaugh": ["https://cdn.frankerfacez.com/emote/64785/2", False],
         "POGGERS": ["https://cdn.frankerfacez.com/emote/214129/2", False],
         "WeirdChamp": ["https://cdn.frankerfacez.com/emote/421124/2", False],
         "HYPERS": ["https://cdn.frankerfacez.com/emote/236895/2", False],
         "Pog": ["https://cdn.frankerfacez.com/emote/210748/2", False],
         "PogO": ["https://cdn.7tv.app/emote/01F6ZGBH98000DP81XYZ6G9AZ9/2x.webp", False],
         "pepeD": ["https://cdn.7tv.app/emote/01F2ZWD6CR000DSBG200DM9SGM/2x.webp", False],
         "peepoClap": ["https://cdn.7tv.app/emote/01F6NET6G00009JYTB75QDKV1S/2x.webp", False],
         "COPIUM": ["https://cdn.7tv.app/emote/01F6ME7ADR0000WDA7ERT9H30R/2x.webp", False],
         "Aware": ["https://cdn.7tv.app/emote/01FFWH9WV80000JT8GHDKHJNZC/2x.webp", False],
         "Clueless": ["https://cdn.7tv.app/emote/01F6T8NM9R0007M5BTFWSP1YSJ/2x.webp", False],
         "ICANT": ["https://cdn.7tv.app/emote/01FA0PBXM8000AD7Y8T9ZMTFZ5/2x.webp", False],
         "Madge": ["https://cdn.7tv.app/emote/01F6ASPNM00009TPCEMWQTT4XX/2x.webp", False],
         "Bedge": ["https://cdn.7tv.app/emote/01F6MXJD8R000F76KNAAV5HDGD/2x.webp", False],
         "NOTED": ["https://cdn.7tv.app/emote/01GEEHRQYG0006MCY6R6BPV3HB/2x.webp", False],
         "BatChest": ["https://cdn.7tv.app/emote/01FH5KYA9R000D4WNXNQW4KVF2/2x.webp", False],
         "GIGACHAD": ["https://cdn.7tv.app/emote/01F6MZGCNG000255K4X1K7NTHR/2x.webp", False],
         "Deadge": ["https://cdn.7tv.app/emote/01F8YE5QNR00081476FRV8XDEZ/2x.webp", False],
         "xdd": ["https://cdn.7tv.app/emote/01FF3R5C30000FF5VVCKV49G6J/2x.webp", False],
         "Okayge": ["https://cdn.7tv.app/emote/01F7GJ0N4R00074A83FVHRDMDB/2x.webp", False],
         "ratJAM": ["https://cdn.7tv.app/emote/01F6QV6G8R0000TEKRM6BFG0Z3/2x.webp", False],
         "pepeJAM": ["https://cdn.7tv.app/emote/01EZY967K0000CYST6006V20T8/2x.webp", False],
         "HUH": ["https://cdn.7tv.app/emote/01FKKW7C1G0008TM5NY9QEFEDW/2x.webp", False],
         "widepeepoHappy": ["https://cdn.frankerfacez.com/emote/270930/2", False],
         "Kapp": ["https://cdn.frankerfacez.com/emote/218860/2", False],
         "Susge": ["https://cdn.7tv.app/emote/01F6S7PENR0008HT14D95H43BY/2x.webp", False],
         "WICKED": ["https://cdn.7tv.app/emote/01F6NM2T080003C6R1CKK0T0P2/2x.webp", False],
         "modCheck": ["https://cdn.7tv.app/emote/01F6FTE8B80008E39HFFQJ7MWS/2x.webp", False],
         "catKISS": ["https://cdn.7tv.app/emote/01F5VW2TKR0003RCV2Z6JBHCST/2x.webp", False],
         "Erm": ["https://cdn.7tv.app/emote/01GNG5CGM000043VNACR8SMB6D/2x.webp", False],
         "Copium": ["https://cdn.7tv.app/emote/01GSFT5JZG000EFDS656AETJY7/2x.webp", False]}


BADGES = {
    "broadcaster": "5527c58c-fb7d-422d-b71b-f309dcb85cc1", "moderator": "3267646d-33f0-4b17-b3df-f923a41db1d0",
    "vip": "b817aba4-fad8-49e2-b88a-7cc744dfa6ec", "partner": "d12a2e27-16f6-41d0-ab77-b780518f00a3",
    "staff": "d97c37bd-a6f5-4c38-8f57-4e4bef88af34", "turbo": "bd444ec6-8f34-4bf9-91f4-af1e3428d80f",
    "premium": "bbbe0db0-a598-423e-86d0-f9fb98ca1933", "artist": "4300a897-03dc-4e83-8c0e-c332fee7057f",
    "gamedev": "85856a4a-eb7d-4e26-a43e-d204a977ade4", "subgifter": "a5ef6c17-2e5b-4d8f-9b80-2779fd722414",
    "founder": "511b78a9-ab37-472f-9569-457753bbe7d3", "glitchcon": "1d4b03b9-51ea-42c9-8f29-698e3c85be3d",
}
def badge_source(badge, px):
    if local(badge):
        return badge
    # smallest drawn size that still covers px, like chatterino's 1x 2x 3x pick
    step = 0 if px <= 18 else 1 if px <= 36 else 2
    if badge.startswith("clanker-"):
        return str(BADGE_DIR / f"{badge}-{(18, 36, 72)[step]}.png")
    return f"https://static-cdn.jtvnw.net/badges/v1/{BADGES[badge]}/{step + 1}"


def badges_for(name, cfg):
    if name != "boss":
        return JOB_BADGES.get(name, []) + [f"clanker-{name if name in CLANKERS else 'default'}"]
    own = cfg["boss_clanker_image"] and str(Path(cfg["boss_clanker_image"]).expanduser().resolve())
    bot = own if own and readable(own, mtime(own)) else f"clanker-{cfg['boss_clanker']}"
    return [b for b in (cfg["boss_badge"], bot) if b not in ("none", "clanker-none")]


def mtime(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


@cache
def readable(path, stamp):
    # stamp is the file's mtime so a fixed or replaced file is checked again
    from PIL import Image
    try:
        with Image.open(path) as im:
            im.verify()
        return True
    except (OSError, SyntaxError, ValueError) as e:
        log(f"own image unreadable path={path} err={type(e).__name__}: {e}", "badge")
        return False


def cache_dir():
    return Path(os.environ.get("SWARM_EMOTE_CACHE") or Path.home() / ".cache/swarm-chat/emotes")


def local(src):
    # image sources are either absolute file paths or urls
    return Path(src).is_absolute()


def log(msg, tag="emotes"):
    print(f"[{tag}] {msg}", file=sys.stderr, flush=True)


def http_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read()


def twitch_defaults():
    return {c: [TWITCH_CDN.format(i), False] for c, i in TWITCH.items()}


def parse_twitch(data):
    # take only the id from the public mirror and build our own dark cdn urls
    out = {}
    for e in data:
        if e["provider"] != 0 or not re.fullmatch(r"\S{1,100}", e["code"]):
            continue
        for image in e["urls"]:
            match = re.fullmatch(r"https://static-cdn\.jtvnw\.net/emoticons/v2/([\w-]+)/default/(?:light|dark)/[123]\.0",
                                 image["url"])
            if match:
                out[e["code"]] = [TWITCH_CDN.format(match[1]), False]
                break
    if not out:
        raise ValueError("empty Twitch emote list")
    return out


def parse_bttv(data):
    return {e["code"]: [f"https://cdn.betterttv.net/emote/{e['id']}/2x.webp", e["code"] in BTTV_ZERO_WIDTH]
            for e in data if not e.get("modifier")}


def parse_ffz(data):
    out = {}
    for k in data["default_sets"]:
        for e in data["sets"][str(k)]["emoticons"]:
            if not e.get("modifier"):
                urls = e.get("animated") or e["urls"]
                out[e["name"]] = [urls.get("2") or urls["1"], False]
    return out


def parse_7tv(data):
    return {e["name"]: ["https:" + e["data"]["host"]["url"] + "/2x.webp", bool(e.get("flags", 0) & 1)]
            for e in data["emotes"] if e["data"].get("listed", True) and not e["data"].get("flags", 0) & 1 << 24}


# lowest precedence first so later providers win on clashes
PROVIDERS = OrderedDict([
    ("7tv", ("https://7tv.io/v3/emote-sets/global", parse_7tv)),
    ("bttv", ("https://api.betterttv.net/3/cached/emotes/global", parse_bttv)),
    ("ffz", ("https://api.frankerfacez.com/v1/set/global", parse_ffz)),
    ("twitch", ("https://emotes.adamcy.pl/v1/global/emotes/twitch", parse_twitch)),
])


def read_index(d):
    try:
        return json.loads((d / "index.json").read_text())
    except (OSError, ValueError):
        return {"ts": 0, "providers": {}}


def save_index(d, idx):
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f"index.json.{os.getpid()}"
    tmp.write_text(json.dumps(idx))
    tmp.replace(d / "index.json")


def merged(idx):
    out = dict(EXTRA)
    for name in PROVIDERS:
        if name == "twitch":
            out.update(twitch_defaults())
        out.update(idx["providers"].get(name, {}))
    return out


def load_index(d, fetch=http_get, now=None, refresh=True):
    now = time.time() if now is None else now
    idx = read_index(d)
    if not refresh or os.environ.get("SWARM_OFFLINE") == "1" or (idx["ts"] and 0 <= now - idx["ts"] < TTL):
        return merged(idx)
    ok, t = [], time.monotonic()
    for name, (url, parse) in PROVIDERS.items():
        try:
            idx["providers"][name] = parse(json.loads(fetch(url)))
            ok.append(name)
        except Exception as e:
            log(f"provider={name} failed={type(e).__name__}: {e} kept={len(idx['providers'].get(name, {}))}")
    if len(ok) == len(PROVIDERS):
        idx["ts"] = now
    try:
        save_index(d, idx)
    except OSError as e:
        log(f"cache write failed={e}")
    out = merged(idx)
    log(f"index ok={','.join(ok)} codes={len(out)} ms={(time.monotonic() - t) * 1000:.0f}")
    return out


PUNCT = "()[]{},.!?:;\"'"


def split_code(piece, codes):
    # exact first, then peel punctuation off the ends, fewest characters first
    lead, trail = len(piece) - len(piece.lstrip(PUNCT)), len(piece) - len(piece.rstrip(PUNCT))
    for cut in range(lead + trail + 1):
        for a in range(max(0, cut - trail), min(lead, cut) + 1):
            core = piece[a:len(piece) - (cut - a)]
            if core in codes:
                return piece[:a], core, piece[len(piece) - (cut - a):]
    return None


def tokenize(text, codes):
    out = []

    def add(piece, hit):
        if not piece:
            return
        if hit or not out or out[-1][1]:
            out.append((piece, hit))
        else:
            out[-1] = (out[-1][0] + piece, False)

    for piece in re.split(r"(\s+)", text):
        found = split_code(piece, codes) if piece.strip() else None
        if found:
            add(found[0], False)
            add(found[1], True)
            add(found[2], False)
        else:
            add(piece, False)
    return out


def group(text, codes):
    # a zero width emote rides on the emote before it, like a hat
    out = []
    for piece, hit in tokenize(text, codes):
        if hit and codes[piece][1] and len(out) >= 2 and out[-2][1] and not out[-1][0].strip():
            gap, prev = out.pop()[0], out.pop()
            out.append((prev[0] + gap + piece, prev[1] + (piece,)))
        else:
            out.append((piece, (piece,) if hit else None))
    return out


# emoji presentation by default, other symbols only become emoji with a trailing fe0f
PRESENT = ("\u231A\u231B\u23E9-\u23EC\u23F0\u23F3\u25FD\u25FE\u2614\u2615\u2648-\u2653\u267F\u2693\u26A1\u26AA\u26AB"
           "\u26BD\u26BE\u26C4\u26C5\u26CE\u26D4\u26EA\u26F2\u26F3\u26F5\u26FA\u26FD\u2705\u270A\u270B\u2728\u274C"
           "\u274E\u2753-\u2755\u2757\u2795-\u2797\u27B0\u27BF\u2B1B\u2B1C\u2B50\u2B55\U0001F000-\U0001FAFF")
MODS = "[\uFE0F\U0001F3FB-\U0001F3FF\U000E0020-\U000E007F]*"
ONE = (f"(?:[\U0001F1E6-\U0001F1FF]{{2}}|[0-9#*]\uFE0F?\u20E3|(?:[{PRESENT}]|[\u00A9\u00AE\u2000-\u3300](?=\uFE0F))"
       f"{MODS})")
EMOJI = re.compile(f"{ONE}(?:\u200D[\u2000-\u3300\U0001F000-\U0001FAFF]{MODS})*")
TWEMOJI = "https://cdn.jsdelivr.net/gh/jdecked/twemoji@v17.0.3/assets/72x72/{}.png"
APPLE_EMOJI = "/System/Library/Fonts/Apple Color Emoji.ttc"
FONTS = ["/usr/share/fonts/noto/NotoColorEmoji.ttf", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
         "C:/Windows/Fonts/seguiemj.ttf"]


def emoji_split(text):
    out, last = [], 0
    for m in EMOJI.finditer(text):
        out += [(text[last:m.start()], False)] * (m.start() > last) + [(m[0], True)]
        last = m.end()
    return out + [(text[last:], False)] * (last < len(text))


def emoji_font():
    if sys.platform == "darwin" and Path(APPLE_EMOJI).is_file():
        return APPLE_EMOJI
    try:
        r = subprocess.run(["fc-match", "-f", "%{file}\n%{color}", "emoji:color=true"], capture_output=True,
                           text=True, timeout=5)
        path, colour = r.stdout.partition("\n")[::2]
        if colour == "True":
            return path
    except (OSError, subprocess.TimeoutExpired):
        pass
    return next((f for f in FONTS if Path(f).is_file()), None)


@cache
def truetype(path):
    # bitmap colour fonts only open at supported strike sizes
    from PIL import ImageFont
    return ImageFont.truetype(path, 160 if path == APPLE_EMOJI else 109)


def render_emoji(seq, height, font):
    # fonts pad their glyph boxes differently, so fit the drawn pixels into a square cell
    from PIL import Image, ImageDraw
    face = truetype(font)
    box = face.getbbox(seq)
    im = Image.new("RGBA", (box[2], box[3]))
    ImageDraw.Draw(im).text((0, 0), seq, font=face, embedded_color=True)
    ink = im.getchannel("A").getbbox()
    # a font without the emoji draws grey letters or a box
    if not ink or not im.convert("RGB").convert("HSV").getchannel("S").getbbox():
        raise ValueError(f"font draws no colour for {seq!r}")
    im = im.crop(ink)
    scale = height / max(im.size)
    im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    cell = Image.new("RGBA", (height, height))
    cell.paste(im, ((height - im.width) // 2, (height - im.height) // 2))
    return cell


def twemoji_url(seq):
    # twemoji names drop fe0f except inside zwj sequences
    cps = [f"{ord(c):x}" for c in seq if "\u200D" in seq or c != "\uFE0F"]
    return TWEMOJI.format("-".join(cps))


def emoji_frames(seq, height, d, font):
    if font:
        try:
            return [(render_emoji(seq, height, font), 100)]
        except ValueError as e:
            log(f"emoji font failed err={e} next=twemoji")
    path = image_file(d, twemoji_url(seq))
    if path is None:
        raise OSError(f"no twemoji for {seq!r}")
    return frames(path, height)


def image_path(d, url):
    return d / "img" / hashlib.sha1(url.encode()).hexdigest()


def image_file(d, url, fetch=http_get):
    path = image_path(d, url)
    if path.is_file():
        return path
    try:
        if os.environ.get("SWARM_OFFLINE") == "1":
            return None
        data = fetch(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}")
        tmp.write_bytes(data)
        tmp.replace(path)
        return path
    except Exception as e:
        log(f"image failed url={url} err={type(e).__name__}: {e}")
        return None


def fix_duration(ms):
    return 100 if not ms or ms <= 10 else int(ms)


def frames(path, height=None, scale=None, count=None):
    from PIL import Image, ImageSequence
    with Image.open(path) as im:
        height = height or max(1, round(im.height * scale))
        out = []
        for f in islice(ImageSequence.Iterator(im), count):
            f = f.convert("RGBA")
            w = max(1, round(f.width * height / f.height))
            out.append((f.resize((w, height), Image.LANCZOS), fix_duration(f.info.get("duration"))))
        return out


def fit_size(w, h, width, height):
    scale = min(1, width / w, height / h)
    return max(1, round(w * scale)), max(1, round(h * scale))


def fit(path, width, height, count=None):
    # every frame, shrunk to fit the box, never enlarged
    from PIL import Image
    with Image.open(path) as im:
        return frames(path, fit_size(im.width, im.height, width, height)[1], count=count)


def matches(word, codes, inner=False, cap=None):
    # prefix hits first, then codes that only contain the word
    w = word.lower()
    if not w:
        return []
    hits = sorted((c for c in codes if w in c.lower() and (inner or c.lower().startswith(w))),
                  key=lambda c: (not c.lower().startswith(w), c.lower(), c))
    return hits[:cap]


def frame_at(durations, t_ms):
    total = sum(durations)
    if not total:
        return 0
    t = t_ms % total
    for i, d in enumerate(durations):
        if t < d:
            return i
        t -= d
    return 0


def stack(base, over):
    # overlay on the union timeline of both loops, capped so long pairs stay cheap
    from PIL import Image
    db, do = [d for _, d in base], [d for _, d in over]
    total = min(max(sum(db), sum(do)), 10000)
    cuts, t = set(), 0
    for seq in (db, do):
        t = 0
        while t < total:
            for d in seq:
                cuts.add(t)
                t += d
    cuts = sorted(c for c in cuts if c < total) + [total]
    out = []
    for a, b in zip(cuts, cuts[1:]):
        bot, top = base[frame_at(db, a)][0], over[frame_at(do, a)][0]
        img = Image.new("RGBA", (max(bot.width, top.width), max(bot.height, top.height)))
        for layer in (bot, top):
            img.alpha_composite(layer, ((img.width - layer.width) // 2, (img.height - layer.height) // 2))
        out.append((img, b - a))
    return out


class Ticker:
    # keeps the latest animated emotes running, older ones hold their first frame
    def __init__(self, cap=60):
        self.cap, self.live = cap, OrderedDict()

    def touch(self, code):
        self.live[code] = True
        self.live.move_to_end(code)
        if len(self.live) > self.cap:
            return self.live.popitem(last=False)[0]
        return None
