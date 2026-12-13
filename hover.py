from functools import lru_cache
import json
import re
import subprocess
from pathlib import Path

import swarmlib as lib

try:
    from pygments import lex as _pyg_lex
    from pygments.lexers import get_lexer_by_name as _pyg_by_name, get_lexer_for_filename as _pyg_for_file
    from pygments.token import Token as _Token
    from pygments.util import ClassNotFound as _ClassNotFound
except ImportError:
    _pyg_lex = _pyg_by_name = _pyg_for_file = _Token = _ClassNotFound = None

# a file name never holds .. before more name, so abc1234..def5678 stays two hashes
EXT = r"\.(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{1,15}"
DOTFILE = r"\.[A-Za-z_][\w-]*(?:\.[\w-]+)*"
REGFILE = rf"(?![\w.-]*\.\.[\w-])[\w-][\w.-]*{EXT}"
DIR = r"(?:(?:/|~/|[A-Za-z]:[\\/])?(?:[\w.-]+[\\/])+)"
FILE = rf"(?:{DIR})?(?:{DOTFILE}|{REGFILE})"
EXTLESS = r"(?:(?:/|~/|\.\.?[\\/]|[A-Za-z]:[\\/]|\.[A-Za-z_][\w-]*[\\/])(?:[\w.-]+[\\/])*[\w.-]+|(?:[\w.-]+[\\/]){2,}[\w.-]+)"
LINES = r"(?::(\d+)(?:-(\d+))?)?"
# a bare hash needs a letter and a digit so plain numbers and words stay text
HASH = r"(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,40}"
ARG = r"(?:[\w.*=-]+|\"[^\"\n]*\"|'[^'\n]*')"
CALL = rf"(?:\((?:{ARG}(?:, ?{ARG})*)?\))?"
# a bare hash or file ref followed by a call is code, not a ref, and a hash may end a range like a..b
BARE = re.compile(rf"(?:(?<![\w/.@+-])({FILE}|{EXTLESS}){LINES}|(?:(?<![\w/.:-])|(?<=\.\.))({HASH}))(?![\w/\\(-])")
NAME = re.compile(rf"(?<![\w/.:@-])(?:[A-Za-z_]\w*\.)*([A-Za-z_]\w*){CALL}(?![\w/@-]|\.\w)")
URL = re.compile(r"\w+://\S+|www\.\S+|[\w.-]+@[\w.-]+:\S+")
PATH = re.compile(rf"({FILE}|(?:(?:/|~/|[A-Za-z]:[\\/])?(?:[\w.-]+[\\/])+[\w.-]+)){LINES}")
IDENT = re.compile(rf"(?:\w+\.)*([A-Za-z_]\w*){CALL}")
ENV = r"[A-Za-z_]\w*=\S*"
FILE_EXTS = frozenset({
    ".py", ".pyi", ".pyw", ".md", ".mdx", ".txt", ".log", ".json", ".jsonl", ".ipynb", ".yml", ".yaml", ".toml",
    ".ini", ".cfg", ".conf", ".xml", ".html", ".htm", ".css", ".scss", ".js", ".jsx", ".ts", ".tsx", ".mjs",
    ".cjs", ".rs", ".go", ".zig", ".c", ".h", ".cpp", ".hpp", ".cc", ".hh", ".java", ".kt", ".swift", ".rb",
    ".php", ".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd", ".sql", ".db", ".sqlite", ".csv", ".tsv",
    ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".tar", ".xz", ".zst",
    ".bz2", ".7z", ".whl", ".exe", ".dll", ".so", ".dylib", ".lock", ".patch", ".diff", ".err", ".out", ".env",
    ".properties", ".xcstrings", ".strings", ".spec", ".rst", ".tex", ".lua", ".r", ".jl", ".ex", ".exs", ".erl",
    ".hs", ".ml", ".clj", ".scala", ".dart", ".vue", ".svelte", ".proto", ".graphql", ".tf", ".hcl", ".nix",
    ".cmake", ".mk", ".service", ".socket", ".timer", ".desktop", ".plist", ".reg", ".inf", ".local",
})
QUOTED = r"\"(?:\\.|[^\"\\])*\"?|'[^']*'?"
WORD = re.compile(rf"(?:{QUOTED}|[^\s\"'])+|\s+")
MAX_PREVIEW_BYTES = 1024 * 1024
ROWS, WIDE, STAT, PATCH = 12, 120, 16, 400
GITHUB = re.compile(r"(?:git@github\.com:|(?:https|ssh)://(?:[^@/]+@)?github\.com/)([\w.-]+)/([\w.-]+?)(?:\.git)?/?")
KEYWORDS = ("and as assert async await break case catch class const continue def del elif else enum except export "
            "extends false False finally fn for from func function if impl import in is lambda let match mut None "
            "nonlocal not null or pass pub raise return self static struct switch this throw true True try type use "
            "var while with yield").split()
APPLE_KEYWORDS = r"set(?= (?:the )?[\w ]+ to \()|on(?= run \w+)"
SYNTAX = re.compile(r"(?P<url>\w+://\S+)"
                    r"|(?P<com>#.*|//.*)"
                    r"|(?P<lt>'[A-Za-z_]\w*(?=[,>)\s:+])(?!'))"
                    r"|(?P<str>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\n\\])*')"
                    r"|(?P<name>\$[A-Za-z_]\w*(?::\w+)?|\[\w+(?:\.\w+)*\](?=::)|"
                    r"(?:(?<=::)|" + "|".join(rf"(?<=\b{w} )" for w in ("def", "class", "func", "fn", "struct")) +
                    r")[A-Za-z_]\w*)"
                    r"|(?P<num>\b(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|0[oO][0-7_]+|\d+(?:\.\d+)?)\b)"
                    r"|(?P<kw>\b(?:" + APPLE_KEYWORDS + "|" + "|".join(KEYWORDS) + r")\b)")
LANG_ALIASES = {"patch": "diff", "txt": "text", "ps1": "powershell", "c++": "cpp", "c#": "csharp", "cs": "csharp"}
PROSE_WORDS = frozenset({
    "a", "an", "and", "at", "check", "edit", "for", "from", "in", "look", "note", "of", "on", "open",
    "or", "read", "see", "the", "to", "try", "use", "view", "vs", "with",
})


def file_ref(m):
    a = int(m[2] or 0)
    return "file", m[1], a, int(m[3] or a)


def bare_refs(text):
    urls = [m.span() for m in URL.finditer(text)]
    return [(m.start(), m.end(), file_ref(m) if m[1] else ("commit", m[4]))
            for m in BARE.finditer(text) if not any(a <= m.start() < b for a, b in urls)]


def is_file_like(path):
    """Return True for unambiguous path strings, dotfiles, or common file extensions."""
    return "/" in path or "\\" in path or path.startswith(".") or Path(path).suffix.lower() in FILE_EXTS


def code_shaped(name):
    # a call, a dotted name or snake case, never an abbreviation like e.g or a plural like file(s)
    return ((name.endswith(")") or "_" in name.strip("_") or "." in name)
            and not re.fullmatch(r"(?:\w\.)+\w|\w+\(e?s\)", name))


def bare_names(text, codes, cap):
    # the first cap distinct names in plain text worth a definition lookup
    urls = [m.span() for m in URL.finditer(text)]
    files = [(a, b) for a, b, ref in bare_refs(text) if ref[0] == "file" and is_file_like(ref[1])]
    out = []
    for m in NAME.finditer(text):
        if (code_shaped(m[0]) and m[0] not in codes and m[0] not in out
                and not any(a <= m.start() < b for a, b in urls)
                and not any(a <= m.start() < b for a, b in files)):
            out.append(m[0])
    return out[:cap]


def name_ref(name):
    return "ident", IDENT.fullmatch(name)[1]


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
    # by the cursor, flipped left or up when it would overflow, never larger than the screen
    w, h = min(w, sw), min(h, sh)
    px = x + off if x + off + w <= sw else x - off - w
    py = y + off if y + off + h <= sh else y - off - h
    return max(0, min(px, sw - w)), max(0, min(py, sh - h)), w, h


def clip(line, n):
    line = line.expandtabs(4)
    return line if len(line) <= n else line[:n - 1] + "\u2026"


def clip_segments(segments, n):
    """Clip (piece, kind) segments to n columns, expanding tabs and adding ellipsis."""
    out, used = [], 0
    for piece, kind in segments:
        piece = piece.expandtabs(4)
        if not piece:
            continue
        if used + len(piece) <= n:
            out.append((piece, kind))
            used += len(piece)
        else:
            keep = max(0, n - 1 - used)
            if keep:
                out.append((piece[:keep], kind))
            elif out and len(out[-1][0]) > 0:
                last_p, last_k = out[-1]
                out[-1] = (last_p[:-1], last_k)
            out.append(("\u2026", None))
            break
    return _coalesce(out)


def _coalesce(tokens):
    out = []
    for piece, kind in tokens:
        if not piece:
            continue
        if out and out[-1][1] == kind:
            out[-1] = (out[-1][0] + piece, kind)
        else:
            out.append((piece, kind))
    return out


@lru_cache(maxsize=64)
def _lexer(lang=None, filename=None):
    if _pyg_lex is None:
        return None
    opts = {"stripnl": False, "stripall": False, "ensurenl": False}
    try:
        if lang:
            return _pyg_by_name(LANG_ALIASES.get(lang, lang), **opts)
        if filename:
            return _pyg_for_file(filename, **opts)
    except _ClassNotFound:
        return None
    return None


def _pyg_kind(ttype):
    if ttype in _Token.Comment:
        return "com"
    if ttype in _Token.Literal.String:
        return "str"
    if ttype in _Token.Literal.Number:
        return "num"
    if ttype in _Token.Generic.Inserted:
        return "add"
    if ttype in _Token.Generic.Deleted:
        return "del"
    if ttype in _Token.Keyword or ttype is _Token.Operator.Word:
        return "kw"
    if (ttype in _Token.Name.Function or ttype in _Token.Name.Class or ttype in _Token.Name.Variable
            or ttype in _Token.Name.Decorator or ttype in _Token.Name.Tag or ttype in _Token.Name.Namespace
            or ttype in _Token.Name.Builtin or ttype in _Token.Name.Constant
            or ttype in _Token.Generic.Subheading):
        return "name"
    return None


def detect_lang(code):
    """Fast deterministic language classifier for untagged inline code chips."""
    if (re.match(r"^(?:---|\+\+\+|@@ |[+-](?!\s*$))", code, re.M)
            and ("\n+" in code or "\n-" in code or code.startswith(("@@ ", "--- ", "+++ ")))):
        return "diff"
    if re.match(r"^\s*(?:(?:SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP)\b(?!\s*\()|WITH\s+\w+\s+AS\s*\()", code, re.I):
        return "sql"
    if "«class " in code or code.startswith("on run ") or re.search(r"\bset (?:the )?[\w ]+ to \(", code):
        return "applescript"
    if "$" in code and ("::" in code or re.search(r"\$[A-Za-z_]\w*\s*=|\[\w+(?:\.\w+)+\]::", code)):
        return "powershell"
    if re.search(r"\bfn\s+\w+|&'[a-z_]|<'[a-z_]", code):
        return "rust"
    stripped = code.lstrip()
    if stripped.startswith(("{", "[")) and (":" in code or re.search(r"\b(?:true|false|null)\b", code)):
        return "json"
    if re.search(r"\b(?:const|let|function)\b|=>|===|!==|(?<!:)//|/\*", code):
        return "js"
    return "python"


def _regex_syntax(line):
    out, last = [], 0
    for m in SYNTAX.finditer(line):
        if m.start() > last:
            out.append((line[last:m.start()], None))
        kind = None if m.lastgroup == "url" else m.lastgroup
        out.append((m[0], kind))
        last = m.end()
    if last < len(line):
        out.append((line[last:], None))
    return _coalesce(out)


def syntax(line, lang=None, filename=None):
    if lang in ("text", "txt"):
        return [(line, None)] if line else []
    if _pyg_lex is not None and (lang or filename):
        lx = _lexer(lang=lang, filename=filename)
        if lx is not None:
            return _pyg_tokens(line, lx, lang=lang)
    return _regex_syntax(line)


def syntax_lines(lines, lang=None, filename=None):
    """Highlight multiple lines preserving cross-line lexer state when available."""
    if not lines:
        return []
    if lang in ("text", "txt"):
        return [[(line, None)] if line else [] for line in lines]
    if _pyg_lex is not None and (lang or filename):
        lx = _lexer(lang=lang, filename=filename)
        if lx is not None:
            per_line, cur = [], []
            for piece, kind in _pyg_tokens("\n".join(lines), lx, lang=lang):
                parts = piece.split("\n")
                for i, part in enumerate(parts):
                    if i:
                        per_line.append(_coalesce(cur))
                        cur = []
                    if part:
                        cur.append((part, kind))
            per_line.append(_coalesce(cur))
            return per_line[:len(lines)]
    return [syntax(line, lang=lang, filename=filename) for line in lines]


def _pyg_tokens(code, lx, lang=None):
    # DiffLexer needs a trailing newline to recognize +/- on the final line
    pad_nl = getattr(lx, "name", "") == "Diff" and not code.endswith("\n")
    src = code + "\n" if pad_nl else code
    tokens = []
    tail = ""
    for ttype, val in _pyg_lex(src, lx):
        if not val:
            continue
        if lang == "applescript" and ttype in _Token.Name.Builtin and val.startswith("set "):
            tokens.append(("set", "kw"))
            tokens.append((val[3:], "name"))
        else:
            kind = _pyg_kind(ttype)
            if kind is None and tail.endswith("::") and ttype in _Token.Name and re.fullmatch(r"[A-Za-z_]\w*", val):
                kind = "name"
            tokens.append((val, kind))
        tail = (tail + val)[-2:]
    if pad_nl and tokens:
        last_val, last_kind = tokens[-1]
        if last_val.endswith("\n"):
            tokens[-1] = (last_val[:-1], last_kind)
    return _coalesce(tokens)


def _regex_syntax(line):
    out, last = [], 0
    for m in SYNTAX.finditer(line):
        if m.start() > last:
            out.append((line[last:m.start()], None))
        kind = None if m.lastgroup in ("url", "lt") else m.lastgroup
        out.append((m[0], kind))
        last = m.end()
    if last < len(line):
        out.append((line[last:], None))
    return _coalesce(out)


NON_SHELL_KW = frozenset(KEYWORDS) - {"export", "type"}


def shell(code):
    # a chip that reads as a command line, as (piece, kind), None for a single word, a ref or other code
    if "\n" in code or code.startswith("on run ") or URL.fullmatch(code):
        return None
    words = WORD.findall(code)
    bare = re.sub(QUOTED, "", code)
    bare_words = [w for w in WORD.findall(bare) if not w.isspace()]
    clean_bare = re.sub(r"\$\([^()\n]*\)|\$\{[^{}\n]*\}", "", bare)
    if (len(words) < 3
            or re.fullmatch(r"[+-]?\d+(?:\.\d+)?", words[0])
            or not (re.fullmatch(r"(?:[A-Za-z]:)?[\w.~/\\+-]+", words[0]) or re.fullmatch(ENV, words[0]))
            or words[0] in NON_SHELL_KW
            or re.search(r"[(){}]", clean_bare)
            or any(w in ("=", "==", "!=", "+=", "+", "*", "/") for w in bare_words)):
        return None
    non_ws = [w for w in words if not w.isspace()]
    has_path = any("/" in w or "\\" in w or PATH.fullmatch(w) for w in non_ws[1:])
    prose_mid = any(w.lower() in PROSE_WORDS for w in bare_words)
    has_signal = (any(re.fullmatch(r"--?[A-Za-z][\w-]*", w) or w == "--" for w in bare_words)
                  or any(w in ("|", "||", "&&", ";", ">", ">>", "<", "2>&1") for w in bare_words)
                  or any(re.fullmatch(ENV, w) for w in bare_words)
                  or bool(re.search(r"\$\([^()\n]+\)|\$\{[^{}\n]+\}", bare))
                  or words[0].endswith(".exe")
                  or (has_path and not prose_mid))
    if not has_signal:
        return None
    out, first = [], True
    for w in words:
        if w.isspace() or w in ("|", "||", "&&", ";"):
            out.append((w, None))
            first = first or not w.isspace()
        elif first and re.fullmatch(ENV, w):
            out += argument(w)
        elif first and w in NON_SHELL_KW:
            return None
        else:
            out += [(w, "cmd")] if first else argument(w)
            first = False
    if first:
        return None
    merged = [out[0]]
    for piece, kind in out[1:]:
        if kind is None and merged[-1][1] is None:
            merged[-1] = (merged[-1][0] + piece, None)
        else:
            merged.append((piece, kind))
    return merged


def argument(word):
    if word[0] in "\"'":
        return [(word, "str")]
    key, eq, value = word.partition("=")
    flag = re.fullmatch(r"--?[A-Za-z][\w-]*", key)
    if eq and value and (flag or re.fullmatch(r"\w+", key)):
        return [(key, "flag" if flag else None), ("=", None), (value, "str" if value[0] in "\"'" else "val")]
    if flag or word == "--":
        return [(word, "flag")]
    if re.fullmatch(r"\$(?:[A-Za-z_]\w*|\{[^{}\n]+\}|\([^()\n]+\))", word):
        return [(word, "val")]
    if re.fullmatch(r"\d+(?:\.\d+)?", word):
        return [(word, "num")]
    return [(word, "path" if "/" in word or "\\" in word or PATH.fullmatch(word) else None)]


def stat(line):
    # diffstat bars like git colours them, plus green and minus red
    m = re.fullmatch(r"(.* \| +\d+ )(\+*)(-*)", line)
    if not m:
        return [(line, None)]
    return [(m[1], None)] + [(part, kind) for part, kind in ((m[2], "add"), (m[3], "del")) if part]


def wrap(segments, measure, width):
    # word wraps (piece, tag) segments to width, a piece that is not text counts as one word
    lines, line, used = [], [], 0

    def add(piece, tag):
        if line and line[-1][1] == tag and isinstance(piece, str) and isinstance(line[-1][0], str):
            line[-1] = (line[-1][0] + piece, tag)
        else:
            line.append((piece, tag))

    for piece, tag in segments:
        for word in re.findall(r"\S+\s*|\s+", piece) if isinstance(piece, str) else [piece]:
            text = isinstance(word, str)
            while word is not None:
                size = measure(word.rstrip() if text else word, tag)
                if used and used + size > width:
                    lines.append(line)
                    line, used = [], 0
                    continue
                cut = len(word) if text else 1
                while text and cut > 1 and measure(word[:cut].rstrip(), tag) > width:
                    cut -= 1
                add(word[:cut] if text else word, tag)
                used += measure(word[:cut], tag) if text else size
                word = word[cut:] or None if text else None
                if word is not None:
                    lines.append(line)
                    line, used = [], 0
    return lines + [line] if line else lines


def toplevel(cwd):
    return (git(cwd, "rev-parse", "--show-toplevel") or "").rstrip("\n") or None


def record(d, cwd):
    (d / "project.json").write_text(json.dumps({"dir": toplevel(cwd)}))


def project(d):
    try:
        p = Path(json.loads((d / "project.json").read_text())["dir"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return p if p.is_dir() and toplevel(p) else None


def git(project, *args):
    try:
        r = subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, errors="strict" if "-z" in args else "replace",
                           timeout=5)
    except (OSError, UnicodeDecodeError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def inside(project, rel):
    # the real file under the project, None for anything that leaves it, links included
    root = project.resolve()
    p = (root / rel).resolve()
    return p if p.is_relative_to(root) and p.is_file() else None


def commit_url(remote, sha):
    m = GITHUB.fullmatch(remote.strip())
    return m and f"https://github.com/{m[1]}/{m[2]}/commit/{sha}"


def on_origin(project, sha):
    # a commit only origin's branches hold has a page on the host, a local one would be a 404
    out = git(project, "branch", "-r", "--contains", sha) or ""
    return any(line.strip().startswith("origin/") for line in out.splitlines())


def patch(project, sha, n=PATCH):
    lines = (git(project, "show", "--stat", "--patch", sha) or "").splitlines()
    cut = [f"[cut at {n} of {len(lines)} lines]"] if len(lines) > n else []
    return "\n".join(lines[:n] + cut) + "\n"


def find(project, path):
    norm = path.replace("\\", "/")
    p = Path(norm)
    if ".." in p.parts:
        return None
    if p.is_absolute():
        root = project.resolve()
        try:
            resolved = p.resolve()
        except OSError:
            return None
        if not resolved.is_relative_to(root):
            return None
        norm = resolved.relative_to(root).as_posix()
    while norm.startswith("./"):
        norm = norm[2:]
    if not norm:
        return None
    hits = (git(project, "ls-files", "-z", "--", f":(glob)**/{norm}") or "").split("\0")
    hits = sorted((h for h in hits if h), key=lambda h: (len(h), h))
    return hits[0] if hits else None


def view(project, kind, rel, a, b):
    path = inside(project, rel)
    # A tracked symlink can point at an untracked file.
    if not path or path != project.resolve() / rel:
        return None
    with path.open("rb") as f:
        data = f.read(MAX_PREVIEW_BYTES + 1)
    if len(data) > MAX_PREVIEW_BYTES or b"\0" in data:
        return None
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return None
    start, end = span(len(lines), a, b)
    rows = [(str(n), clip(lines[n - 1], WIDE), a <= n <= b) for n in range(start, end + 1)]
    return kind, f"{rel}:{a}" if a else rel, rows, path


def lookup(project, refs):
    # first ref that resolves wins as (kind, title, rows of (gutter, text, hot), click target), else None
    for ref in refs:
        if ref[0] == "file":
            rel = find(project, ref[1])
            if rel:
                return view(project, "file", rel, ref[2], ref[3])
        elif ref[0] == "commit":
            sha = (git(project, "rev-parse", "--verify", "-q", f"{ref[1]}^{{commit}}") or "").strip()
            if not sha:
                continue
            out = git(project, "show", "--stat", "--date=short", "--format=%h %an %ad%n%s", sha) or ""
            lines = [clip(line, WIDE) for line in out.splitlines() if line.strip()][:STAT]
            if not lines:
                continue
            return "commit", lines[0], [("", line, i == 0) for i, line in enumerate(lines[1:])], sha
        else:
            out = git(project, "grep", "-z", "-o", "-n", "-I", "-w", "-E", f"(def|class) {ref[1]}")
            if out:
                rel, n, _ = out.split("\0", 2)
                return view(project, "def", rel, int(n), int(n))
    return None
