import json
import logging
import os
import re
from pathlib import Path

import emotes

# key: (default, options page, label), the options dialog is built from this table
SPEC = {
    "image_hover": (True, "Images", "Show a full size preview when hovering a picture"),
    "image_hover_max": (800, "Images", "Largest preview width and height in px"),
    "mention_hover": (True, "Mentions", "Hovering an @mention shows the message it replies to"),
    "at_popup": (True, "Mentions", "Typing @ opens a list of agents"),
    "emote_popup": (True, "Emotes", "Typing : and two letters opens the emote list"),
    "emoji_images": (True, "Emotes", "Show emoji as colour pictures"),
    "code_style": (True, "Code", "Style inline code"),
    "code_hover": (True, "Code", "Hovering code, file names or commits shows their context"),
    "bare_names": (6, "Code", "Most bare code names per message looked up as definitions"),
    "click_files": (True, "Code", "Clicking a file name or definition shows its file in the file manager"),
    "click_commits": (True, "Code", "Clicking a commit opens it on GitHub"),
    "emote_every": (3, "Agents", "Agents put an emote in about one message in N, findings never"),
    "banter": (True, "Agents", "Agents banter and react to each other"),
    "banter_every": (3, "Agents", "About one agent message in N is banter"),
    "temperature": (0.5, "Agents", "Default personality temperature, 0 dry to 1 wild"),
    "nested_subagents": (True, "Agents", "Agents hand hands-on work to their own subagents"),
    "max_subagents": (3, "Agents", "Most subagents one agent runs at a time"),
    "stall_minutes": (5, "Agents", "Watch flags a claim owner silent this many minutes"),
    "social": (True, "Agents", "Agents share work, ask for feedback and post images"),
    "chat_delay": (True, "Chat", "Agent lines appear after a short typing delay"),
    "chat_delay_min_ms": (300, "Chat", "Shortest typing delay in ms"),
    "chat_delay_max_ms": (2000, "Chat", "Longest typing delay in ms"),
    "boss_badge": ("broadcaster", "You", "Your Twitch badge"),
    "boss_clanker": ("none", "You", "Your clanker badge after it"),
    "boss_clanker_image": ("", "You", "Your own PNG as the clanker badge, empty for none"),
    "boss_name": ("THE_BOSS", "You", "Your name in the room, 1 to 25 letters, digits or _"),
    "update_check": (True, "Updates", "Look for a new release on GitHub every few hours and offer it in the input bar"),
}
DEFAULTS = {k: v[0] for k, v in SPEC.items()}
LIMITS = {"image_hover_max": (64, 4000), "emote_every": (1, 20), "banter_every": (1, 20), "temperature": (0.0, 1.0),
          "max_subagents": (1, 8), "stall_minutes": (1, 60), "bare_names": (0, 20), "chat_delay_min_ms": (0, 5000),
          "chat_delay_max_ms": (0, 10000)}
# key: allowed values, the options dialog shows these as a dropdown
CHOICES = {"boss_badge": ["none", *emotes.BADGES], "boss_clanker": ["none", *emotes.CLANKERS]}
# key: the whole text must match, anything else keeps the default, the room's own names stay taken
PATTERNS = {"boss_name": r"(?!(?i:swarm|manager)$)[A-Za-z0-9_]{1,25}"}
log = logging.getLogger("swarm.cfg")


def path():
    if os.environ.get("SWARM_CONFIG"):
        return Path(os.environ["SWARM_CONFIG"])
    base = os.environ.get("APPDATA") if os.name == "nt" else os.environ.get("XDG_CONFIG_HOME")
    return Path(base or Path.home() / ".config", "swarm-chat", "settings.json")


def load(file=None):
    file = Path(file or path())
    try:
        saved = json.loads(file.read_text())
    except FileNotFoundError:
        saved = {}
    except (OSError, ValueError) as e:
        log.warning(f"[cfg] unreadable path={file} err={type(e).__name__}: {e}, using defaults")
        saved = {}
    if not isinstance(saved, dict):
        log.warning(f"[cfg] unreadable path={file} err=not an object but {type(saved).__name__}, using defaults")
        saved = {}
    return {k: valid(k, saved.get(k)) for k in DEFAULTS}


def valid(key, value):
    # a value of the wrong type keeps the default, bools are not ints here but ints are floats
    kind = type(DEFAULTS[key])
    if kind is float and type(value) is int:
        value = float(value)
    if type(value) is not kind or value not in CHOICES.get(key, (value,)):
        return DEFAULTS[key]
    if key in PATTERNS and not re.fullmatch(PATTERNS[key], value):
        return DEFAULTS[key]
    lo, hi = LIMITS.get(key, (value, value))
    return min(max(value, lo), hi) if kind is not bool else value


def save(file, values):
    file = Path(file or path())
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps({k: values[k] for k in DEFAULTS if k in values}, indent=1))
    os.replace(tmp, file)


def pages():
    out = {}
    for key, (_, page, _) in SPEC.items():
        out.setdefault(page, []).append(key)
    return out


def coerce(key, raw):
    # text from an options control back to the setting's type, None when it does not parse
    kind = type(DEFAULTS[key])
    if kind is bool:
        return bool(raw)
    try:
        return valid(key, kind(raw.strip() if kind is not str else raw))
    except ValueError:
        return None
