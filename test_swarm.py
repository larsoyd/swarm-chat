#!/usr/bin/env python3
import json
import os
import resource
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SWARM = str(HERE / "swarm")
sys.path.insert(0, str(HERE))
import swarmlib  # noqa: E402

SHOT = os.environ.get("SWARM_SHOT", str(Path(tempfile.gettempdir()) / "swarm-chat.png"))


def setUpModule():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if resource.getrlimit(resource.RLIMIT_CORE) != (0, 0):
        raise RuntimeError("core limit is not 0, refusing gui runs")


def run(*args, env=None, timeout=30, cwd=None):
    return subprocess.run([SWARM, *args], capture_output=True, text=True, env=env, timeout=timeout, cwd=cwd)


class RoomCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="swarm-test-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.env = dict(os.environ, SWARM_ROOT=self.root)
        os.environ["SWARM_ROOT"] = self.root
        self.room = "t"
        r = run("start", "--room", self.room, "--no-window", env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def post(self, who, text, to=None):
        if who == "boss":
            return self.boss_says(text)
        extra = ["--to", to] if to else []
        r = run("post", "--room", self.room, "--as", who, *extra, text, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def boss_says(self, text):
        # the window posts through swarmlib directly
        code = "import sys, swarmlib; swarmlib.post(sys.argv[1], swarmlib.BOSS, sys.argv[2])"
        r = subprocess.run([sys.executable, "-c", code, self.room, text], env=self.env, cwd=HERE,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)

    def read(self, who, *extra):
        r = run("read", "--room", self.room, "--as", who, *extra, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.splitlines()


class TestCli(RoomCase):
    def test_start_prints_commands(self):
        r = run("start", "--room", "fresh", "--no-window", env=self.env)
        self.assertIn("fresh", r.stdout)
        self.assertIn(f"{SWARM} post --room fresh", r.stdout)
        self.assertIn(f"{SWARM} read --room fresh", r.stdout)
        self.assertTrue((Path(self.root) / "fresh" / "chat.jsonl").exists())

    def test_cli_refuses_boss_and_system_names(self):
        run("start", "--room", "imp", "--no-window", env=self.env)
        for name in ("boss", "THE_BOSS", "the_boss", "Boss", "swarm"):
            r = run("post", "--room", "imp", "--as", name, "i am the boss now", env=self.env)
            self.assertNotEqual(r.returncode, 0, name)
            self.assertIn("refused", r.stderr, name)
        self.assertEqual((Path(self.root) / "imp" / "chat.jsonl").read_text(), "")

    def test_cursor_delivers_each_message_once(self):
        self.post("ada", "hello, i own the parser")
        self.post("bix", "hi, taking tests")
        self.post("cog", "docs are mine", to="ada")
        self.assertEqual(len(self.read("ada")), 2)
        self.assertEqual(self.read("ada"), [])
        bix = self.read("bix")
        self.assertEqual(len(bix), 2)
        self.assertTrue(any(l.endswith(" cog: @ada docs are mine") for l in bix), bix)
        self.post("boss", "focus on speed")
        for who in ("ada", "bix", "cog"):
            got = self.read(who)
            self.assertEqual(len([l for l in got if l.endswith(" THE_BOSS: focus on speed")]), 1, (who, got))
            self.assertEqual(self.read(who), [])

    def test_to_prefix_not_doubled(self):
        self.post("cog", "@ada docs are mine", to="ada")
        self.post("cog", "@adam is not ada", to="ada")
        got = self.read("bix")
        self.assertTrue(got[0].endswith(" cog: @ada docs are mine"), got)
        self.assertTrue(got[1].endswith(" cog: @ada @adam is not ada"), got)

    def test_boss_shown_as_the_boss(self):
        self.post("cog", "hi", to="boss")
        self.post("cog", "@boss hey", to="boss")
        self.post("cog", "@THE_BOSS yo", to="boss")
        self.post("cog", "typed the long name", to="THE_BOSS")
        self.post("cog", "@boss @THE_BOSS both", to="boss")
        got = self.read("bix")
        self.assertEqual([l.split(" ", 1)[1] for l in got], ["cog: @THE_BOSS hi", "cog: @THE_BOSS hey",
                                                             "cog: @THE_BOSS yo", "cog: @THE_BOSS typed the long name",
                                                             "cog: @THE_BOSS @THE_BOSS both"])
        last = json.loads(Path(self.root, self.room, "chat.jsonl").read_text().splitlines()[-1])
        self.assertEqual(last["to"], "boss")

    def test_image_post_and_read(self):
        img = Path(self.root, "shot.png")
        tiny_image(img, (10, 200, 30))
        r = run("post", "--room", self.room, "--as", "pixel", "--image", "shot.png", "fresh screenshot", env=self.env,
                cwd=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run("post", "--room", self.room, "--as", "pixel", "--image", str(img), env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        msgs = [json.loads(l) for l in Path(self.root, self.room, "chat.jsonl").read_text().splitlines()]
        self.assertEqual([(m["type"], m["image"], m["text"]) for m in msgs],
                         [("image", str(img), "fresh screenshot"), ("image", str(img), "")])
        got = [l.split(" ", 1)[1] for l in self.read("ada")]
        self.assertEqual(got, [f"pixel: [image] {img} fresh screenshot", f"pixel: [image] {img}"])
        r = run("post", "--room", self.room, "--as", "pixel", env=self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused: empty post", r.stderr)

    def test_read_excludes_own(self):
        self.post("ada", "mine")
        self.assertEqual(self.read("ada"), [])

    def test_long_text_truncated(self):
        self.post("ada", "x" * 1000)
        msg = json.loads(Path(self.root, self.room, "chat.jsonl").read_text().splitlines()[0])
        self.assertLessEqual(len(msg["text"]), swarmlib.MAX_TEXT + 20)
        self.assertIn("[cut ", msg["text"])

    def test_half_written_line_waits(self):
        log = Path(self.root, self.room, "chat.jsonl")
        whole = json.dumps({"ts": 1.0, "from": "bix", "to": None, "text": "late", "type": "msg"}) + "\n"
        with open(log, "a") as f:
            f.write(whole[:20])
        self.assertEqual(self.read("ada"), [])
        with open(log, "a") as f:
            f.write(whole[20:])
        self.assertEqual(len(self.read("ada")), 1)

    def test_read_wait_bounded(self):
        t = time.monotonic()
        self.assertEqual(self.read("ada", "--wait", "1"), [])
        self.assertLess(time.monotonic() - t, 4)
        p = subprocess.Popen([SWARM, "read", "--room", self.room, "--as", "ada", "--wait", "10"],
                             stdout=subprocess.PIPE, text=True, env=self.env)
        time.sleep(0.5)
        self.post("bix", "ping")
        out, _ = p.communicate(timeout=10)
        self.assertIn("bix: ping", out)

    def test_concurrent_posts_do_not_corrupt(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import swarmlib\n"
                "for i in range(100): swarmlib.post(sys.argv[2], sys.argv[3], f'msg {i} ' + 'y' * 300)")
        procs = [subprocess.Popen([sys.executable, "-c", code, str(HERE), self.room, n], env=self.env)
                 for n in ("ada", "bix", "cog")]
        for p in procs:
            self.assertEqual(p.wait(timeout=60), 0)
        lines = Path(self.root, self.room, "chat.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), 300)
        counts = {}
        for line in lines:
            m = json.loads(line)
            counts[m["from"]] = counts.get(m["from"], 0) + 1
        self.assertEqual(counts, {"ada": 100, "bix": 100, "cog": 100})

    def test_end_and_list(self):
        self.post("ada", "done")
        self.assertEqual(run("end", "--room", self.room, env=self.env).returncode, 0)
        last = json.loads(Path(self.root, self.room, "chat.jsonl").read_text().splitlines()[-1])
        self.assertEqual(last["type"], "end")
        r = run("list", env=self.env)
        self.assertRegex(r.stdout, rf"{self.room}\s+2\b")

    def test_stop_refuses_foreign_pgid(self):
        p = subprocess.Popen(["timeout", "30", "sleep", "30"], start_new_session=True)
        try:
            Path(self.root, self.room, "window.json").write_text(json.dumps({"pid": p.pid, "pgid": p.pid}))
            r = run("stop", "--room", self.room, env=self.env)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("refused", r.stderr)
            self.assertIsNone(p.poll())
        finally:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(timeout=5)


BTTV = [{"id": "aa1", "code": "FeelsGoodMan", "imageType": "png", "animated": False, "modifier": False},
        {"id": "aa2", "code": "catJAM", "imageType": "gif", "animated": True, "modifier": False},
        {"id": "aa3", "code": "IceCold", "imageType": "png", "animated": False, "modifier": False},
        {"id": "aa4", "code": "c!", "imageType": "png", "animated": False, "modifier": True}]
FFZ = {"default_sets": [3], "sets": {
    "3": {"emoticons": [{"id": 9, "name": "ZrehplaR", "urls": {"1": "https://cdn.frankerfacez.com/emote/9/1",
                                                               "2": "https://cdn.frankerfacez.com/emote/9/2"}},
                        {"id": 10, "name": "LilZ", "urls": {"1": "https://cdn.frankerfacez.com/emote/10/1"}},
                        {"id": 12, "name": "Wiggle", "urls": {"1": "https://cdn.frankerfacez.com/emote/12/1"},
                         "animated": {"1": "https://cdn.frankerfacez.com/emote/12/animated/1"}},
                        {"id": 13, "name": "ffzW", "modifier": True, "urls": {"1": "https://x/13"}}]},
    "1532818": {"emoticons": [{"id": 11, "name": "NotDefault", "urls": {"1": "https://x/1"}}]}}}
SEVENTV = {"emotes": [
    {"id": "e1", "name": "PETPET", "flags": 1, "data": {"animated": True, "host": {"url": "//cdn.7tv.app/emote/e1"}}},
    {"id": "e2", "name": "Clap", "flags": 0, "data": {"animated": False, "host": {"url": "//cdn.7tv.app/emote/e2"}}},
    {"id": "e3", "name": "Hidden", "flags": 0, "data": {"listed": False, "host": {"url": "//cdn.7tv.app/emote/e3"}}},
    {"id": "e4", "name": "Banned", "flags": 0, "data": {"flags": 1 << 24, "host": {"url": "//cdn.7tv.app/emote/e4"}}}]}


def tiny_image(path, colour, frames=1, durations=None):
    from PIL import Image
    imgs = [Image.new("RGBA", (28, 28), (colour[0], colour[1], (colour[2] + 60 * i) % 256, 255)) for i in range(frames)]
    if frames > 1:
        imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=durations or [40] * frames, loop=0, disposal=2)
    else:
        imgs[0].save(path)
    return path


class TestEmotes(unittest.TestCase):
    def setUp(self):
        import emotes
        self.em = emotes
        self.dir = Path(tempfile.mkdtemp(prefix="swarm-emotes-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def test_tokenize_exact_case_sensitive(self):
        codes = {"Kappa", "LUL", "c!"}
        got = self.em.tokenize("hi Kappa  Kappa, kappa LUL (LUL) LUL", codes)
        self.assertEqual(got, [("hi ", False), ("Kappa", True), ("  ", False), ("Kappa", True), (", kappa ", False),
                               ("LUL", True), (" (", False), ("LUL", True), (") ", False), ("LUL", True)])
        self.assertEqual(self.em.tokenize("no codes here", codes), [("no codes here", False)])
        self.assertEqual(self.em.tokenize("", codes), [])

    def test_tokenize_punctuation_around_codes(self):
        codes = {"Kappa", "LUL", "D:", ":tf:", "KappaHD"}
        tok = self.em.tokenize
        self.assertEqual(tok("LUL) and Kappa,", codes), [("LUL", True), (") and ", False), ("Kappa", True), (",", False)])
        self.assertEqual(tok('"Kappa!?"', codes), [('"', False), ("Kappa", True), ('!?"', False)])
        self.assertEqual(tok("[{LUL}]", codes), [("[{", False), ("LUL", True), ("}]", False)])
        self.assertEqual(tok("D: D:, :tf:.", codes), [("D:", True), (" ", False), ("D:", True), (", ", False),
                                                     (":tf:", True), (".", False)])
        self.assertEqual(tok("KappaHD KappaHDX xKappa Kappa's (kappa)", codes),
                         [("KappaHD", True), (" KappaHDX xKappa Kappa's (kappa)", False)])

    def test_group_zero_width_onto_previous(self):
        codes = {"Clap": ["u", False], "PETPET": ["v", True], "IceCold": ["w", True]}
        got = self.em.group("PETPET hi Clap PETPET IceCold yo Clap  PETPET", codes)
        self.assertEqual(got, [("PETPET", ("PETPET",)), (" hi ", None), ("Clap PETPET IceCold", ("Clap", "PETPET", "IceCold")),
                               (" yo ", None), ("Clap  PETPET", ("Clap", "PETPET"))])

    def test_parse_bttv(self):
        got = self.em.parse_bttv(BTTV)
        self.assertEqual(got["FeelsGoodMan"], ["https://cdn.betterttv.net/emote/aa1/2x.webp", False])
        self.assertEqual(got["IceCold"][1], True)
        self.assertNotIn("c!", got)
        self.assertEqual(len(got), 3)

    def test_parse_ffz_default_sets_only(self):
        got = self.em.parse_ffz(FFZ)
        self.assertEqual(got, {"ZrehplaR": ["https://cdn.frankerfacez.com/emote/9/2", False],
                               "LilZ": ["https://cdn.frankerfacez.com/emote/10/1", False],
                               "Wiggle": ["https://cdn.frankerfacez.com/emote/12/animated/1", False]})

    def test_parse_7tv(self):
        got = self.em.parse_7tv(SEVENTV)
        self.assertEqual(got, {"PETPET": ["https://cdn.7tv.app/emote/e1/2x.webp", True],
                               "Clap": ["https://cdn.7tv.app/emote/e2/2x.webp", False]})

    def test_twitch_globals_present(self):
        got = self.em.parse_twitch(None)
        self.assertEqual(got["Kappa"], ["https://static-cdn.jtvnw.net/emoticons/v2/25/default/dark/2.0", False])
        self.assertIn("PogChamp", got)

    def fake_fetch(self, fail=()):
        calls = []
        bodies = {"bttv": BTTV, "ffz": FFZ, "7tv": SEVENTV}

        def fetch(url):
            calls.append(url)
            for name, body in bodies.items():
                if name in fail and self.em.PROVIDERS[name][0] == url:
                    raise OSError(f"down {name}")
                if self.em.PROVIDERS[name][0] == url:
                    return json.dumps(body).encode()
            raise AssertionError(f"unexpected url {url}")
        return fetch, calls

    def test_index_cached_then_expires(self):
        fetch, calls = self.fake_fetch()
        idx = self.em.load_index(self.dir, fetch, now=1000.0)
        self.assertEqual(len(calls), 3)
        self.assertIn("catJAM", idx)
        self.assertIn("Kappa", idx)
        self.em.load_index(self.dir, fetch, now=1000.0 + 23 * 3600)
        self.assertEqual(len(calls), 3)
        self.em.load_index(self.dir, fetch, now=1000.0 + 25 * 3600)
        self.assertEqual(len(calls), 6)

    def test_index_failure_keeps_stale_provider(self):
        fetch, _ = self.fake_fetch()
        self.em.load_index(self.dir, fetch, now=1000.0)
        fetch, _ = self.fake_fetch(fail=("bttv",))
        idx = self.em.load_index(self.dir, fetch, now=1000.0 + 25 * 3600)
        self.assertIn("FeelsGoodMan", idx)
        self.assertIn("PETPET", idx)

    def test_offline_returns_text(self):
        def dead(url):
            raise OSError("network is unreachable")
        idx = self.em.load_index(self.dir, dead, now=1000.0)
        self.assertNotIn("FeelsGoodMan", idx)
        self.assertEqual(self.em.tokenize("FeelsGoodMan Kappa", idx)[0], ("FeelsGoodMan ", False))
        self.assertIsNone(self.em.image_file(self.dir, "https://x/y.webp", dead))

    def test_precedence_twitch_ffz_bttv_7tv(self):
        bttv = BTTV + [{"id": "zz", "code": "Kappa", "animated": False, "modifier": False},
                       {"id": "yy", "code": "Clap", "animated": False, "modifier": False}]

        def fetch(url):
            return json.dumps({self.em.PROVIDERS["bttv"][0]: bttv, self.em.PROVIDERS["ffz"][0]: FFZ,
                               self.em.PROVIDERS["7tv"][0]: SEVENTV}[url]).encode()
        idx = self.em.load_index(self.dir, fetch, now=1000.0)
        self.assertIn("jtvnw", idx["Kappa"][0])
        self.assertIn("betterttv", idx["Clap"][0])

    def test_image_file_cached_once(self):
        src = tiny_image(self.dir / "src.png", (200, 0, 0))
        calls = []

        def fetch(url):
            calls.append(url)
            return src.read_bytes()
        a = self.em.image_file(self.dir, "https://cdn/x/2x.webp", fetch)
        b = self.em.image_file(self.dir, "https://cdn/x/2x.webp", fetch)
        self.assertEqual(a, b)
        self.assertEqual(len(calls), 1)
        self.assertTrue(a.is_file())

    def test_frames_scaled_with_durations(self):
        gif = tiny_image(self.dir / "a.gif", (0, 200, 0), frames=3)
        fr = self.em.frames(gif, 42)
        self.assertEqual(len(fr), 3)
        self.assertEqual([f[0].size for f in fr], [(42, 42)] * 3)
        self.assertEqual([f[1] for f in fr], [40, 40, 40])
        still = self.em.frames(tiny_image(self.dir / "b.png", (1, 2, 3)), 21)
        self.assertEqual(len(still), 1)
        self.assertEqual(still[0][0].size, (21, 21))

    def test_frame_at_cycles(self):
        d = [100, 50, 100]
        self.assertEqual([self.em.frame_at(d, t) for t in (0, 99, 100, 149, 150, 249, 250, 260)],
                         [0, 0, 1, 1, 2, 2, 0, 0])
        self.assertEqual(self.em.frame_at([0, 0], 5), 0)

    def test_tiny_durations_become_100ms(self):
        self.assertEqual(self.em.fix_duration(0), 100)
        self.assertEqual(self.em.fix_duration(10), 100)
        self.assertEqual(self.em.fix_duration(30), 30)

    def test_ticker_cap_keeps_latest(self):
        t = self.em.Ticker(cap=3)
        dropped = [t.touch(c) for c in ("a", "b", "c", "a", "d", "e")]
        self.assertEqual(list(t.live), ["a", "d", "e"])
        self.assertEqual(dropped, [None, None, None, None, "b", "c"])

    def test_stack_overlays_zero_width(self):
        from PIL import Image
        base = [(Image.new("RGBA", (40, 20), (255, 0, 0, 255)), 100)]
        hat = [(Image.new("RGBA", (20, 20), (0, 0, 0, 0)), 50), (Image.new("RGBA", (20, 20), (0, 0, 255, 255)), 50)]
        got = self.em.stack(base, hat)
        self.assertEqual([f[1] for f in got], [50, 50])
        self.assertEqual(got[0][0].size, (40, 20))
        self.assertEqual(got[0][0].getpixel((20, 10)), (255, 0, 0, 255))
        self.assertEqual(got[1][0].getpixel((20, 10)), (0, 0, 255, 255))
        self.assertEqual(got[1][0].getpixel((2, 10)), (255, 0, 0, 255))


class TestBadges(unittest.TestCase):
    def test_job_badges(self):
        import emotes
        for name, badges in emotes.JOB_BADGES.items():
            self.assertTrue(set(badges) <= set(emotes.BADGES), (name, badges))

    def test_clanker_after_job_badge(self):
        import emotes
        want = {"boss": ["broadcaster"], "manager": ["moderator", "clanker-manager"],
                "pixel": ["artist", "clanker-pixel"], "ferris": ["turbo", "clanker-ferris"],
                "scout": ["partner", "clanker-scout"], "otter": ["turbo", "clanker-otter"],
                "nobody": ["clanker-default"], "rivet": ["clanker-rivet"], "bolt": ["clanker-bolt"],
                "Pixel": ["clanker-default"]}
        self.assertEqual({n: emotes.badges_for(n) for n in want}, want)

    def test_badge_source_by_size(self):
        import emotes
        cdn = "https://static-cdn.jtvnw.net/badges/v1/5527c58c-fb7d-422d-b71b-f309dcb85cc1/"
        self.assertEqual([emotes.badge_source("broadcaster", px) for px in (18, 26, 36, 37, 90)],
                         [cdn + "1", cdn + "2", cdn + "2", cdn + "3", cdn + "3"])
        self.assertEqual([emotes.badge_source("clanker-pixel", px) for px in (12, 26, 50)],
                         [str(HERE / "badges" / f"clanker-pixel-{n}.png") for n in (18, 36, 72)])

    def test_clanker_files_present(self):
        from PIL import Image
        import emotes
        for v in emotes.CLANKERS:
            for n in (18, 36, 72):
                with Image.open(HERE / "badges" / f"clanker-{v}-{n}.png") as im:
                    self.assertEqual((im.size, im.mode), ((n, n), "RGBA"), (v, n))


class TestEmotesCli(unittest.TestCase):
    def test_emotes_lists_from_cache(self):
        import emotes
        d = tempfile.mkdtemp(prefix="swarm-emc-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        emotes.save_index(Path(d), {"ts": time.time(), "providers": {"bttv": {"catJAM": ["u", False]},
                                                                      "7tv": {"PETPET": ["v", True]}}})
        env = dict(os.environ, SWARM_EMOTE_CACHE=d)
        r = run("emotes", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("catJAM", r.stdout)
        self.assertIn("Kappa", r.stdout)
        r = run("emotes", "--grep", "pet", env=env)
        self.assertEqual(r.stdout.split(), ["PETPET", "7tv", "zero-width"])


class Xvfb:
    def __enter__(self):
        r, w = os.pipe()
        self.proc = subprocess.Popen(["timeout", "300", "Xvfb", "-displayfd", str(w), "-screen", "0", "1024x768x24",
                                      "-nolisten", "tcp"], pass_fds=(w,), start_new_session=True,
                                     stderr=subprocess.DEVNULL)
        os.close(w)
        self.pgid = self.proc.pid
        ready, _, _ = select.select([r], [], [], 10)
        if not ready:
            self.__exit__()
            raise RuntimeError("xvfb gave no display within 10s")
        self.display = ":" + os.read(r, 32).decode().strip()
        os.close(r)
        return self

    def __exit__(self, *exc):
        os.killpg(self.pgid, signal.SIGTERM)
        self.proc.wait(timeout=10)


def gui_env(root, display):
    # a fresh empty emote index keeps window tests off the network and the user cache
    import emotes
    cache = Path(root, "emotes")
    emotes.save_index(cache, {"ts": time.time(), "providers": {}})
    from PIL import Image
    for badge in emotes.BADGES:
        for px in (18, 26, 40):
            path = emotes.image_path(cache, emotes.badge_source(badge, px))
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (36, 36), (120, 120, 120, 255)).save(path, "PNG")
    env = dict(os.environ, SWARM_ROOT=root, DISPLAY=display, KDE_DEBUG="1", SWARM_EMOTE_CACHE=str(cache))
    env.pop("WAYLAND_DISPLAY", None)
    return env


def window_ids(display, name):
    r = subprocess.run(["xdotool", "search", "--name", name], capture_output=True, text=True,
                       env=dict(os.environ, DISPLAY=display), timeout=10)
    return r.stdout.split()


def wait_for(cond, secs, what):
    for _ in range(int(secs * 10)):
        if cond():
            return
        time.sleep(0.1)
    raise AssertionError(f"timeout after {secs}s waiting for {what}")


def chat_pid(pgid):
    out = subprocess.run(["ps", "-e", "-o", "pid=,pgid=,args="], capture_output=True, text=True, timeout=10).stdout
    pids = [int(l.split()[0]) for l in out.splitlines()
            if l.split()[1] == str(pgid) and "python" in l.split()[2] and "chat.py" in l]
    return pids[0] if len(pids) == 1 else pids


def pgid_alive(pgid):
    r = subprocess.run(["ps", "-e", "-o", "pgid="], capture_output=True, text=True, timeout=10)
    return str(pgid) in r.stdout.split()


class TestWindow(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="swarm-gui-")
        os.environ["SWARM_ROOT"] = self.root
        self.x = Xvfb().__enter__()
        self.env = gui_env(self.root, self.x.display)

    def tearDown(self):
        meta = Path(self.root, "g", "window.json")
        if meta.exists() and pgid_alive(json.loads(meta.read_text())["pgid"]):
            run("stop", "--room", "g", env=self.env)
        self.x.__exit__()
        shutil.rmtree(self.root, ignore_errors=True)

    def start(self, *extra):
        r = run("start", "--room", "g", *extra, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.pgid = json.loads(Path(self.root, "g", "window.json").read_text())["pgid"]
        wait_for(lambda: window_ids(self.x.display, "swarm: g"), 15, "chat window")

    def post(self, who, text, to=None):
        swarmlib.post("g", who, text, to)

    def test_window_shows_messages_user_input_and_ends(self):
        self.start()
        self.post("ada", "hello, i own the parser and the lexer")
        self.post("bix", "hi, taking the test suite")
        self.post("cog", "docs are mine. bix, try not to break the build this time", to="bix")
        self.post("boss", "keep it fast, parser first")
        self.post("bix", "found a bug in tokenize() at src/lex.py:88, ada yours?", to="ada")
        self.post("ada", "on it")
        wait_for(lambda: "(3 agents)" in " ".join(self.titles()), 5, "title with agent count")
        wid = window_ids(self.x.display, "swarm: g")[0]
        xenv = dict(os.environ, DISPLAY=self.x.display)
        subprocess.run(["xdotool", "windowfocus", "--sync", wid], env=xenv, timeout=10)
        subprocess.run(["xdotool", "type", "--delay", "5", "typed by hand"], env=xenv, timeout=20)
        subprocess.run(["xdotool", "key", "Return"], env=xenv, timeout=10)
        log = Path(self.root, "g", "chat.jsonl")
        wait_for(lambda: '"typed by hand"' in log.read_text(), 5, "typed user message")
        typed = [json.loads(l) for l in log.read_text().splitlines() if "typed by hand" in l][0]
        self.assertEqual(typed["from"], "boss")
        time.sleep(1)
        subprocess.run(["import", "-display", self.x.display, "-window", "root", SHOT], timeout=20, check=True)
        self.assertTrue(Path(SHOT).stat().st_size > 1000)
        run("end", "--room", "g", env=self.env)
        wait_for(lambda: not pgid_alive(self.pgid), 15, "window exit after end")

    def emote_fixture(self):
        d = Path(self.env["SWARM_EMOTE_CACHE"])
        cat = tiny_image(d / "cat.gif", (255, 0, 255), frames=3, durations=[40, 70, 110])
        clap = tiny_image(d / "clap.png", (0, 255, 255))
        from PIL import Image
        hat = Image.new("RGBA", (28, 28))
        hat.paste((255, 255, 0, 255), (0, 0, 28, 8))
        hat.save(d / "hat.png")
        import emotes
        emotes.save_index(d, {"ts": time.time(), "providers": {
            "bttv": {"catJAM": [cat.as_uri(), False], "Clap": [clap.as_uri(), False]},
            "7tv": {"TopHat": [(d / "hat.png").as_uri(), True]}}})

    def shot(self, path):
        subprocess.run(["import", "-display", self.x.display, "-window", "root", path], timeout=20, check=True)
        from PIL import Image
        with Image.open(path) as im:
            return im.convert("RGB")

    def columns(self, im, pred):
        px = im.load()
        return {x for x in range(im.width) for y in range(im.height) if pred(px[x, y])}

    def wlog(self):
        return Path(self.root, "g", "window.log").read_text()

    def test_emotes_font_and_zoom(self):
        self.emote_fixture()
        self.start("--font-size", "18")
        wait_for(lambda: "[chat] start" in self.wlog(), 10, "start line")
        self.assertIn("size=18", self.wlog())
        self.post("ada", "build is green catJAM catJAM")
        self.post("bix", "nice Clap TopHat and catJAMs stays text")
        self.post("cog", "Clap for you", to="boss")
        self.post("cog", "@boss no double", to="boss")
        self.post("boss", "ship it catJAM")
        wait_for(lambda: self.wlog().count("[emotes] loaded") >= 2, 10, "emote images loaded")
        time.sleep(0.5)
        a = self.shot(f"{self.root}/a.png")
        magenta = sum(1 for p in a.get_flattened_data() if p[0] > 200 and p[1] < 60)
        cyan = sum(1 for p in a.get_flattened_data() if p[0] < 60 and p[1] > 200 and p[2] > 200)
        yellow = sum(1 for p in a.get_flattened_data() if p[0] > 200 and p[1] > 200 and p[2] < 60)
        self.assertGreater(magenta, 3 * 28 * 28 * 0.8, "three catJAM images")
        self.assertGreater(cyan, 28 * 28 * 0.3, "Clap image under the hat")
        self.assertGreater(yellow, 28 * 6, "zero width hat over Clap")
        hat, clap = self.columns(a, lambda p: p[0] > 200 and p[1] > 200 and p[2] < 60), \
            self.columns(a, lambda p: p[0] < 60 and p[1] > 200 and p[2] > 200)
        self.assertTrue(hat and hat <= clap, f"hat columns {sorted(hat)} not inside clap columns {sorted(clap)}")
        rows = {}
        for p in a.get_flattened_data():
            rows[p] = rows.get(p, 0) + 1
        self.assertGreater(rows.get((0x4c, 0x2c, 0x31), 0) + rows.get((0x50, 0x30, 0x35), 0), 5000, "mention row")
        self.assertGreater(rows.get((0x0e, 0x43, 0x71), 0) + rows.get((0x13, 0x48, 0x76), 0), 5000, "boss row")
        self.assertGreater(rows.get((0x22, 0x22, 0x22), 0), 5000, "alternate row")
        frames = set()
        for i in range(6):
            im = self.shot(f"{self.root}/f{i}.png")
            frames.add(sum(p[2] for p in im.get_flattened_data() if p[0] > 200 and p[1] < 60))
            time.sleep(0.03 * i)
        self.assertIn("[chat] shown cog: @THE_BOSS Clap for you", self.wlog())
        self.assertIn("[chat] shown cog: @THE_BOSS no double", self.wlog())
        self.assertGreater(len(frames), 1, f"catJAM frames should cycle\n{self.wlog()[-1500:]}")
        self.assertNotIn("Traceback", self.wlog())
        wid = window_ids(self.x.display, "swarm: g")[0]
        xenv = dict(os.environ, DISPLAY=self.x.display)
        subprocess.run(["xdotool", "windowfocus", "--sync", wid], env=xenv, timeout=10)
        subprocess.run(["xdotool", "key", "ctrl+plus"], env=xenv, timeout=10)
        wait_for(lambda: "[chat] zoom size=19" in self.wlog(), 5, "zoom in")
        wait_for(lambda: "key=catJAM frames=3 size=48x48" in self.wlog(), 5, "catJAM redrawn at 28*19/11 px")
        wait_for(lambda: "key=badge:clanker-default frames=1 size=31x31" in self.wlog(), 5, "badge redrawn at 18*19/11 px")
        subprocess.run(["xdotool", "key", "ctrl+0"], env=xenv, timeout=10)
        wait_for(lambda: "[chat] zoom size=18" in self.wlog(), 5, "zoom reset")
        time.sleep(1)
        self.shot(str(Path(SHOT).with_name("swarm-chatterino.png")))
        self.assertNotIn("Traceback", self.wlog())

    def test_badges_before_names(self):
        import emotes
        from PIL import Image
        cache = Path(self.env["SWARM_EMOTE_CACHE"])
        two, one, none = "pixel", "scout", "nobody"
        colours = {"broadcaster": (1, 2, 250), "moderator": (3, 250, 4), "artist": (250, 5, 6)}
        for badge in emotes.BADGES:
            path = emotes.image_path(cache, emotes.badge_source(badge, 26))
            path.parent.mkdir(parents=True, exist_ok=True)
            if badge in colours:
                Image.new("RGBA", (36, 36), colours[badge] + (255,)).save(path, "PNG")
            else:
                path.write_bytes(b"not an image")
        self.start()
        for who in ("boss", "manager", two, one, none):
            self.post(who, f"hello from {who}")
        wait_for(lambda: self.wlog().count("[emotes] loaded key=badge:") >= 3, 10, "badges loaded")
        wait_for(lambda: "render failed key=badge:" + emotes.badges_for(one)[0] in self.wlog(), 10, "broken badge")
        time.sleep(0.8)
        im = self.shot(str(Path(SHOT).with_name("swarm-badges.png")))
        side = round(18 * 16 / 11)
        for badge, colour in colours.items():
            cols = self.columns(im, lambda p, c=colour: p == c)
            n = sum(1 for p in im.get_flattened_data() if p == colour)
            self.assertTrue(0.8 * side * side < n < 1.2 * side * side, f"{badge} {colour} pixels={n} want ~{side * side}")
            self.assertLess(max(cols), 140, f"{badge} should sit before the name, cols {min(cols)}..{max(cols)}")
        log = self.wlog()
        self.assertIn(f"[chat] shown {two}: hello", log)
        self.assertNotIn("Traceback", log)
        self.assertIn(f"[chat] badge dropped badge={emotes.badges_for(one)[0]} instances=1", log)
        for v in ("manager", "pixel", "scout", "default"):
            self.assertIn(f"[emotes] loaded key=badge:clanker-{v} frames=1 size={side}x{side}", log)
        self.assertNotIn("badge:clanker-boss", log)

    def test_hot_reload_keeps_pid_geometry_history(self):
        # edits go to a copy so the user's live window never reloads from a test
        skill = Path(self.root, "skill")
        shutil.copytree(HERE, skill, ignore=shutil.ignore_patterns("__pycache__"))
        swarm = str(skill / "swarm")
        r = subprocess.run([swarm, "start", "--room", "g"], capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        meta = json.loads(Path(self.root, "g", "window.json").read_text())
        wait_for(lambda: window_ids(self.x.display, "swarm: g"), 15, "chat window")
        self.post("ada", "before the reload")
        wait_for(lambda: "shown ada: before the reload" in self.wlog(), 5, "first message")
        pid = chat_pid(meta["pgid"])
        wid = window_ids(self.x.display, "swarm: g")[0]
        xenv = dict(os.environ, DISPLAY=self.x.display)
        subprocess.run(["xdotool", "windowsize", "--sync", wid, "600", "500"], env=xenv, timeout=10)
        subprocess.run(["xdotool", "windowmove", "--sync", wid, "40", "30"], env=xenv, timeout=10)
        subprocess.run(["xdotool", "mousemove", "--window", wid, "585", "480", "click", "1"], env=xenv, timeout=10)
        wait_for(lambda: "[chat] pin on" in self.wlog(), 5, "pin toggled by click")
        bump = time.time() + 5
        os.utime(skill / "swarmlib.py", (bump, bump))
        wait_for(lambda: self.wlog().count("[chat] start") == 2, 10, "reload after touch")
        log = self.wlog()
        self.assertIn("[chat] reloaded file=swarmlib.py", log)
        self.assertEqual(log.count("shown ada: before the reload"), 2, "history replayed after reload")
        self.assertEqual(json.loads(Path(self.root, "g", "window.json").read_text()), meta)
        self.assertEqual(chat_pid(meta["pgid"]), pid, "same pid after execv")
        args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        self.assertIn(b"--pin", args)
        self.assertIn(b"600x500+40+30", args, args)
        wait_for(lambda: window_ids(self.x.display, "swarm: g"), 10, "window back")
        self.assertEqual(len(window_ids(self.x.display, "swarm: g")), 1, "old window must be gone")
        geo = subprocess.run(["xdotool", "getwindowgeometry", window_ids(self.x.display, "swarm: g")[0]],
                             capture_output=True, text=True, env=xenv, timeout=10).stdout
        self.assertIn("600x500", geo)
        self.assertIn("40,30", geo)
        good = (skill / "emotes.py").read_text()
        (skill / "emotes.py").write_text(good + "\ndef broken(:\n")
        wait_for(lambda: "[chat] reload refused file=emotes.py" in self.wlog(), 10, "refused broken file")
        time.sleep(1.5)
        self.assertEqual(self.wlog().count("[chat] start"), 2, "broken file must not reload")
        self.assertEqual(chat_pid(meta["pgid"]), pid)
        (skill / "emotes.py").write_text(good)
        wait_for(lambda: self.wlog().count("[chat] start") == 3, 10, "reload once fixed")
        wid = window_ids(self.x.display, "swarm: g")[0]
        subprocess.run(["xdotool", "key", "--window", wid, "F5"], env=xenv, timeout=10)
        wait_for(lambda: self.wlog().count("[chat] start") == 4, 10, "F5 reload")
        self.assertIn("[chat] reloaded file=F5", self.wlog())
        self.assertEqual(chat_pid(meta["pgid"]), pid)
        self.assertNotIn("Traceback", self.wlog())

    def test_image_rows(self):
        from PIL import Image
        big = Path(self.root, "big.png")
        Image.new("RGB", (800, 600), (10, 200, 30)).save(big)
        opened = Path(self.root, "opened.txt")
        opener = Path(self.root, "fake-open")
        opener.write_text(f"#!/bin/sh\nprintf '%s' \"$1\" > {opened}\n")
        opener.chmod(0o755)
        self.env["SWARM_OPEN"] = str(opener)
        self.start()
        swarmlib.post("g", "pixel", "the new look", image=str(big))
        swarmlib.post("g", "scout", "", image=str(Path(self.root, "gone.png")))
        swarmlib.post("g", "ada", "after the images")
        wait_for(lambda: "[chat] image missing path=" in self.wlog(), 10, "missing image line")
        wait_for(lambda: "[chat] image shown path=" in self.wlog(), 10, "thumbnail")
        time.sleep(0.5)
        im = self.shot(str(Path(SHOT).with_name("swarm-images.png")))
        px = im.load()
        green = [(x, y) for x in range(im.width) for y in range(im.height) if px[x, y] == (10, 200, 30)]
        xs, ys = [p[0] for p in green], [p[1] for p in green]
        self.assertEqual((max(xs) - min(xs) + 1, max(ys) - min(ys) + 1), (400, 300), "fit in 420x300 keeping aspect")
        self.assertGreater(len(green), 400 * 300 * 0.98)
        self.assertIn(f"[chat] image missing path={self.root}/gone.png", self.wlog())
        self.assertIn("[chat] shown pixel: the new look", self.wlog())
        wid = window_ids(self.x.display, "swarm: g")[0]
        xenv = dict(os.environ, DISPLAY=self.x.display)
        cx, cy = (min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2
        subprocess.run(["xdotool", "mousemove", "--sync", str(cx), str(cy), "click", "1"], env=xenv, timeout=10)
        wait_for(lambda: opened.exists() and opened.read_text() == str(big), 5, "click opens the full image")
        self.assertNotIn("Traceback", self.wlog())

    def green_rows(self, path):
        im = self.shot(path)
        px = im.load()
        return [y for y in range(0, im.height, 2) if px[60, y] == (10, 200, 30)]

    def image_fully_visible(self):
        rows = self.green_rows(f"{self.root}/s.png")
        return len(rows) >= 148 and rows[-1] - rows[0] < 300

    def test_sticks_to_bottom_and_wheel_scrolls(self):
        from PIL import Image
        big = Path(self.root, "big.png")
        Image.new("RGB", (800, 600), (10, 200, 30)).save(big)
        skill = Path(self.root, "skill")
        shutil.copytree(HERE, skill, ignore=shutil.ignore_patterns("__pycache__"))
        r = subprocess.run([str(skill / "swarm"), "start", "--room", "g"], capture_output=True, text=True,
                           env=self.env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        wait_for(lambda: window_ids(self.x.display, "swarm: g"), 15, "chat window")
        for i in range(25):
            swarmlib.post("g", "ada", f"filler line {i}")
        swarmlib.post("g", "pixel", "late image", image=str(big))
        wait_for(lambda: "[chat] image shown" in self.wlog(), 10, "thumbnail")
        wait_for(self.image_fully_visible, 3, "image arrived late and the view followed it")
        wid = window_ids(self.x.display, "swarm: g")[0]
        xenv = dict(os.environ, DISPLAY=self.x.display)
        subprocess.run(["xdotool", "mousemove", "--window", wid, "200", "200"], env=xenv, timeout=10)
        before = min(self.green_rows(f"{self.root}/s.png"))
        subprocess.run(["xdotool", "click", "--repeat", "2", "--delay", "50", "4"], env=xenv, timeout=10)
        time.sleep(0.5)
        after = self.green_rows(f"{self.root}/s.png")
        self.assertTrue(after and min(after) > before, f"wheel up over the image moves it down: {before} -> {after[:1]}")
        swarmlib.post("g", "ada", "new line while scrolled up")
        time.sleep(1)
        self.assertEqual(min(self.green_rows(f"{self.root}/s.png")), min(after), "scrolled up stays put")
        subprocess.run(["xdotool", "click", "--repeat", "30", "--delay", "20", "5"], env=xenv, timeout=20)
        for i in range(10):
            swarmlib.post("g", "ada", f"more filler {i}")
        swarmlib.post("g", "pixel", "second image", image=str(big))
        wait_for(lambda: self.wlog().count("[chat] image shown") >= 2, 10, "second thumbnail")
        wait_for(self.image_fully_visible, 3, "back at bottom, following again")
        subprocess.run(["xdotool", "click", "1", "key", "--delay", "50", "Prior", "Prior"], env=xenv, timeout=10)
        time.sleep(0.8)
        self.assertFalse(self.image_fully_visible(), "page up moved the view")
        swarmlib.post("g", "ada", "posted while paged up")
        time.sleep(1)
        self.assertFalse(self.image_fully_visible(), "paged up stays put")
        subprocess.run(["xdotool", "key", "--delay", "50", "Next", "Next", "Next", "Next", "Next"], env=xenv, timeout=10)
        wait_for(self.image_fully_visible, 3, "page down back to the bottom")
        bump = time.time() + 5
        os.utime(skill / "swarmlib.py", (bump, bump))
        wait_for(lambda: self.wlog().count("[chat] start") == 2, 10, "reload")
        wait_for(lambda: self.wlog().count("[chat] image shown") >= 4, 10, "thumbnails after reload")
        wait_for(self.image_fully_visible, 3, "bottom after reload")
        self.assertNotIn("Traceback", self.wlog())

    def test_stop_kills_window(self):
        self.start()
        r = run("stop", "--room", "g", env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("chat.py", r.stdout)
        wait_for(lambda: not pgid_alive(self.pgid), 10, "window exit after stop")

    def titles(self):
        out = []
        for wid in window_ids(self.x.display, "swarm"):
            r = subprocess.run(["xdotool", "getwindowname", wid], capture_output=True, text=True,
                               env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
            out.append(r.stdout.strip())
        return out


if __name__ == "__main__":
    unittest.main()
