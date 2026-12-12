import json
import os
from pathlib import Path

# key: (default, options page, label), the options dialog is built from this table
SPEC = {
    "image_hover": (True, "Images", "Show a full size preview when hovering a picture"),
    "image_hover_max": (800, "Images", "Largest preview width and height in px"),
    "mention_hover": (True, "Mentions", "Hovering an @mention shows the message it replies to"),
    "at_popup": (True, "Mentions", "Typing @ opens a list of agents"),
    "emote_popup": (True, "Emotes", "Typing : and two letters opens the emote list"),
    "code_style": (True, "Code", "Style inline code"),
    "code_hover": (True, "Code", "Hovering code, file names or commits shows their context"),
    "emote_every": (3, "Agents", "Agents put an emote in about one message in N"),
    "banter_every": (3, "Agents", "About one agent message in N is banter"),
    "temperature": (0.5, "Agents", "Default personality temperature, 0 dry to 1 wild"),
    "nested_subagents": (True, "Agents", "Agents hand hands-on work to their own subagents"),
    "max_subagents": (3, "Agents", "Most subagents one agent runs at a time"),
    "social": (True, "Agents", "Agents share work, ask for feedback and post images"),
}
DEFAULTS = {k: v[0] for k, v in SPEC.items()}


def path():
    if os.environ.get("SWARM_CONFIG"):
        return Path(os.environ["SWARM_CONFIG"])
    base = os.environ.get("APPDATA") if os.name == "nt" else os.environ.get("XDG_CONFIG_HOME")
    return Path(base or Path.home() / ".config", "swarm-chat", "settings.json")


def load(file=None):
    try:
        saved = json.loads(Path(file or path()).read_text())
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    # a value of the wrong type keeps the default, bools are not ints here
    return {k: saved[k] if type(saved.get(k)) is type(v) else v for k, v in DEFAULTS.items()}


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
        return kind(raw.strip() if kind is not str else raw)
    except ValueError:
        return None
