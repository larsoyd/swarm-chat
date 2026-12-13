#!/usr/bin/env python3
import argparse
import ast
import contextlib
import functools
import hashlib
import http.server
import io
import json
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
import urllib.parse
import zipfile
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
SWARM = str(HERE / "swarm")
# SWARM_EXE points the cli tests at a frozen build
CMD = [os.environ["SWARM_EXE"]] if os.environ.get("SWARM_EXE") else [sys.executable, SWARM]
sys.path.insert(0, str(HERE))
# the suite never reads the user's own settings
os.environ["SWARM_CONFIG"] = str(Path(tempfile.gettempdir(), f"swarm-test-{os.getpid()}", "settings.json"))
import swarmlib  # noqa: E402

PRINTED = swarmlib.command(Path(CMD[-1]).resolve().as_posix(), bool(os.environ.get("SWARM_EXE")))

SHOT = os.environ.get("SWARM_SHOT", str(Path(tempfile.gettempdir()) / "swarm-chat.png"))


def setUpModule():
    if swarmlib.WINDOWS:
        return
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if resource.getrlimit(resource.RLIMIT_CORE) != (0, 0):
        raise RuntimeError("core limit is not 0, refusing gui runs")


def run(*args, env=None, timeout=30, cwd=None):
    return subprocess.run([*CMD, *args], capture_output=True, text=True, env=env, timeout=timeout, cwd=cwd)


class RoomCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="swarm-test-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.env = dict(os.environ, SWARM_ROOT=self.root, SWARM_CONFIG=str(Path(self.root, "settings.json")))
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
    def test_codex_worker_commands_from_another_directory(self):
        r = run("protocol", "--room", self.room, "--as", "otter", cwd=self.root, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        cmds = dict(re.findall(r"^  (post|read|claims): (\S+ .*?)(?:   \(|$)", r.stdout, re.M))
        self.assertEqual(run("claim", "--room", self.room, "--as", "otter", "tests", env=self.env).returncode, 0)
        self.post("manager", "check the tests", to="otter")
        cmds["post"] = cmds["post"].replace('[--to NAME] [--image FILE] "text"', '--to manager "taking the tests"')
        cmds["read"] = cmds["read"].replace(" [--wait SECS]", "")
        output = {}
        for name in ("claims", "read", "post"):
            self.assertTrue(cmds[name].startswith(PRINTED + " "), cmds[name])
            r = run(*shlex.split(cmds[name].removeprefix(PRINTED), posix=not swarmlib.WINDOWS), cwd=self.root,
                    env=self.env)
            self.assertEqual(r.returncode, 0, r.stderr)
            output[name] = r.stdout
        self.assertIn("tests\totter", output["claims"])
        self.assertIn("manager: @otter check the tests", output["read"])
        self.assertEqual(self.read("otter"), [])
        self.assertIn("otter: @manager ", self.read("manager")[0])

    def test_window_check_requires_a_window(self):
        r = run("start", "--no-window", "--wait-ready", "--room", "bad", env=self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--no-window", r.stderr)
        self.assertFalse(Path(self.root, "bad").exists())

    def test_start_prints_commands(self):
        r = run("start", "--room", "fresh", "--no-window", env=self.env)
        self.assertIn("fresh", r.stdout)
        self.assertIn(f"{PRINTED} post --room fresh", r.stdout)
        self.assertIn(f"{PRINTED} read --room fresh", r.stdout)
        self.assertTrue((Path(self.root) / "fresh" / "chat.jsonl").exists())

    def test_start_records_project_dir(self):
        repo = Path(self.root, "repo")
        (repo / "sub").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=10)
        r = run("start", "--room", "inrepo", "--no-window", env=self.env, cwd=repo / "sub")
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(Path(self.root, "inrepo", "project.json").read_text())
        self.assertEqual(Path(got["dir"]).resolve(), repo.resolve(), "git toplevel of the caller")
        plain = Path(tempfile.mkdtemp(prefix="swarm-plain-"))
        self.addCleanup(shutil.rmtree, plain, ignore_errors=True)
        r = run("start", "--room", "outside", "--no-window", env=self.env, cwd=plain)
        got = json.loads(Path(self.root, "outside", "project.json").read_text())
        self.assertIsNone(got["dir"])
        import hover
        self.assertIsNone(hover.project(Path(self.root, "outside")))
        self.assertIsNone(hover.project(Path(self.root, "none")), "no record means no code hover")

    def test_cli_refuses_boss_and_system_names(self):
        run("start", "--room", "imp", "--no-window", env=self.env)
        for name in ("boss", "THE_BOSS", "the_boss", "Boss", "swarm"):
            r = run("post", "--room", "imp", "--as", name, "i am the boss now", env=self.env)
            self.assertNotEqual(r.returncode, 0, name)
            self.assertIn("refused", r.stderr, name)
        self.assertEqual((Path(self.root) / "imp" / "chat.jsonl").read_text(), "")

    def test_claim_is_first_come_and_refuses_others(self):
        run("start", "--room", "job", "--no-window", env=self.env)
        r = run("claim", "--room", "job", "--as", "ink", "swap gif", env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run("claim", "--room", "job", "--as", "manager", "  Swap  GIF ", env=self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused: 'swap gif' is claimed by ink", r.stderr)
        self.assertEqual(run("claim", "--room", "job", "--as", "ink", "swap gif", env=self.env).returncode, 0)
        self.assertIn("swap gif\tink", run("claims", "--room", "job", env=self.env).stdout)
        r = run("release", "--room", "job", "--as", "manager", "swap gif", env=self.env)
        self.assertIn("refused", r.stderr)
        self.assertEqual(run("release", "--room", "job", "--as", "ink", "swap gif", env=self.env).returncode, 0)
        self.assertEqual(run("claim", "--room", "job", "--as", "manager", "swap gif", env=self.env).returncode, 0)
        log = (Path(self.root) / "job" / "chat.jsonl").read_text()
        self.assertNotIn("claimed", log, "claims lock silently, the agent says it in its own words")
        self.assertNotIn("released", log)
        self.assertIn("refused", run("claim", "--room", "job", "--as", "THE_BOSS", "x", env=self.env).stderr)
        self.assertIn("is not claimed", run("release", "--room", "job", "--as", "ink", "nothing", env=self.env).stderr)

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

    def name_boss(self, name):
        Path(self.env["SWARM_CONFIG"]).write_text(json.dumps({"boss_name": name}))

    def test_named_boss_is_addressed_and_shown_by_name(self):
        self.name_boss("Chief_9")
        self.post("cog", "hi", to="Chief_9")
        self.post("cog", "lower case works", to="chief_9")
        self.post("cog", "old name still works", to="THE_BOSS")
        self.post("cog", "@boss @THE_BOSS @chief_9 @Chief_90 all")
        self.boss_says("ship it")
        got = [l.split(" ", 1)[1] for l in self.read("bix")]
        self.assertEqual(got, ["cog: @Chief_9 hi", "cog: @Chief_9 lower case works", "cog: @Chief_9 old name still works",
                               "cog: @Chief_9 @Chief_9 @Chief_9 @Chief_90 all", "Chief_9: ship it"])
        sent = [json.loads(l) for l in Path(self.root, self.room, "chat.jsonl").read_text().splitlines()]
        self.assertEqual([m["to"] for m in sent[:3]], ["boss"] * 3, "the room file keeps the boss id")
        self.assertEqual(sent[-1]["from"], "boss")

    def test_named_boss_name_is_reserved(self):
        self.name_boss("Chief_9")
        for name in ("Chief_9", "chief_9", "THE_BOSS", "boss"):
            r = run("post", "--room", self.room, "--as", name, "i am the boss now", env=self.env)
            self.assertIn("refused", r.stderr, name)
            self.assertIn("refused", run("claim", "--room", self.room, "--as", name, "x", env=self.env).stderr, name)
        self.assertEqual(Path(self.root, self.room, "chat.jsonl").read_text(), "")
        self.name_boss("pixel")
        r = run("post", "--room", self.room, "--as", "pixel", "hello", env=self.env)
        self.assertIn("refused: 'pixel' is the boss name, pick another callsign", r.stderr)

    def test_named_boss_reply_gate(self):
        self.name_boss("Chief_9")
        self.boss_says("@ada status?")
        self.boss_says("who owns the docs?")
        for who, cmd in (("ada", "read"), ("manager", "watch")):
            t = time.monotonic()
            r = run(cmd, "--room", self.room, *(["--as", who] if cmd == "read" else []), "--wait", "20", env=self.env)
            self.assertLess(time.monotonic() - t, 5, f"{who} {cmd} blocked with the boss waiting")
            self.assertIn("Chief_9 is waiting on you", r.stdout)
            self.assertIn(f"--as {who} --to Chief_9", r.stdout.splitlines()[-1])
        self.post("ada", "on it", to="Chief_9")
        self.post("manager", "@Chief_9 cog owns the docs")
        self.read("ada")
        self.read("manager")
        for who in ("ada", "manager"):
            t = time.monotonic()
            self.assertEqual(self.read(who, "--wait", "1"), [], f"{who} replied, so the wait blocks again")
            self.assertGreater(time.monotonic() - t, 0.9)

    def test_image_post_and_read(self):
        img = Path(self.root, "shot.png")
        tiny_image(img, (10, 200, 30))
        r = run("post", "--room", self.room, "--as", "pixel", "--image", "shot.png", "fresh screenshot", env=self.env,
                cwd=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run("post", "--room", self.room, "--as", "pixel", "--image", str(img), env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        msgs = [json.loads(l) for l in Path(self.root, self.room, "chat.jsonl").read_text().splitlines()]
        self.assertEqual([(m["type"], m["text"]) for m in msgs], [("image", "fresh screenshot"), ("image", "")])
        for msg in msgs:
            self.assertTrue(Path(msg["image"]).is_absolute())
            self.assertTrue(img.samefile(msg["image"]))
        got = [l.split(" ", 1)[1] for l in self.read("ada")]
        self.assertEqual(got, [f"pixel: [image] {msgs[0]['image']} fresh screenshot",
                               f"pixel: [image] {msgs[1]['image']}"])
        r = run("post", "--room", self.room, "--as", "pixel", env=self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused: empty post", r.stderr)

    def test_read_prints_utf8(self):
        self.post("ada", "ship it \U0001f680 \u65e5\u672c \u00e6\u00f8\u00e5")
        r = subprocess.run([*CMD, "read", "--room", self.room, "--as", "bix"], capture_output=True, env=self.env,
                           timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ada: ship it \U0001f680 \u65e5\u672c \u00e6\u00f8\u00e5", r.stdout.decode("utf-8"))

    def test_read_excludes_own(self):
        self.post("ada", "mine")
        self.assertEqual(self.read("ada"), [])

    def chat(self):
        return [json.loads(l) for l in Path(self.root, self.room, "chat.jsonl").read_text().splitlines()]

    def test_long_post_splits_at_spaces(self):
        text = " ".join(f"w{i:03d}" for i in range(200))
        self.post("ada", text, to="bix")
        msgs = self.chat()
        self.assertEqual(len(msgs), 3)
        self.assertTrue(all(len(m["text"]) <= swarmlib.MAX_TEXT for m in msgs))
        self.assertEqual(" ".join(m["text"] for m in msgs), text)
        self.assertEqual({(m["from"], m["to"], m["type"]) for m in msgs}, {("ada", "bix", "msg")})

    def test_long_word_is_hard_split(self):
        r = run("post", "--room", self.room, "--as", "ada", "  " + "y" * 437 + "\n\n", env=self.env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual([m["text"] for m in self.chat()], ["y" * 400, "y" * 37])

    def test_long_image_post_keeps_the_image_on_the_first_chunk(self):
        tiny_image(Path(self.root, "shot.png"), (10, 200, 30))
        r = run("post", "--room", self.room, "--as", "pixel", "--image", "shot.png", "x" * 450, env=self.env,
                cwd=self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        msgs = self.chat()
        self.assertEqual([(m["type"], "image" in m, m["text"]) for m in msgs],
                         [("image", True, "x" * 400), ("msg", False, "x" * 50)])

    def test_post_at_the_cap_is_one_quiet_message(self):
        r = run("post", "--room", self.room, "--as", "ada", "z" * 400, env=self.env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual([m["text"] for m in self.chat()], ["z" * 400])

    def test_half_written_line_waits(self):
        log = Path(self.root, self.room, "chat.jsonl")
        whole = json.dumps({"ts": 1.0, "from": "bix", "to": None, "text": "late", "type": "msg"}) + "\n"
        with open(log, "a") as f:
            f.write(whole[:20])
        self.assertEqual(self.read("ada"), [])
        with open(log, "a") as f:
            f.write(whole[20:])
        self.assertEqual(len(self.read("ada")), 1)

    def test_watch_routes_attention_without_consuming_manager_reads(self):
        self.post("manager", "@otter can you check?")
        self.post("pixel", "@otter-cut or @managerial?")
        self.post("pixel", "ready", to="otter")
        self.post("otter", "look @manager")
        self.boss_says("hello")
        args = ("watch", "--room", self.room, "--idle", "otter", "--wait", "0")
        r = run(*args, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual([line.split(" ", 1)[1] for line in lines[:-1]],
                         ["pixel: @otter ready", "otter: look @manager", "THE_BOSS: hello"])
        self.assertIn("--as manager --to THE_BOSS", lines[-1])
        self.post("manager", "hi", to="boss")
        self.assertEqual(run(*args, env=self.env).stdout, "")
        self.assertEqual(len(self.read("manager")), 4)
        self.post("pixel", "@otter still there?")
        self.assertEqual(run("watch", "--room", self.room, "--wait", "0", env=self.env).stdout, "")
        run("end", "--room", self.room, env=self.env)
        self.assertIn("swarm ended", run(*args, env=self.env).stdout)

    def test_watch_waits_past_chatter_for_boss(self):
        self.post("pixel", "comparing notes")
        with subprocess.Popen([*CMD, "watch", "--room", self.room, "--wait", "6"],
                              stdout=subprocess.PIPE, text=True, env=self.env) as watcher:
            time.sleep(0.5)
            self.boss_says("how is it going?")
            out, _ = watcher.communicate(timeout=8)
        self.assertEqual(watcher.returncode, 0)
        self.assertEqual(out.partition(" ")[2].strip(), "THE_BOSS: how is it going?")

    def said_ago(self, who, mins, text="on it"):
        msg = {"ts": time.time() - mins * 60, "from": who, "to": None, "text": text, "type": "msg"}
        with open(Path(self.root, self.room, "chat.jsonl"), "a") as f:
            f.write(json.dumps(msg) + "\n")

    def watch(self, *extra):
        r = run("watch", "--room", self.room, "--wait", "0", *extra, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.splitlines()

    def stall_room(self):
        self.said_ago("manager", 20, "kickoff")
        for who, task in (("gauge", "bench: cold start"), ("otter", "docs"), ("manager", "merge")):
            self.assertEqual(run("claim", "--room", self.room, "--as", who, task, env=self.env).returncode, 0)
        self.said_ago("gauge", 12)
        self.said_ago("otter", 1)

    def test_watch_flags_only_silent_owners_once(self):
        self.stall_room()
        want = ('[swarm] gauge silent 12 min holding "bench: cold start", check it and its worker, '
                'then post status for THE_BOSS')
        self.assertEqual(self.watch(), [want])
        self.assertEqual(self.watch(), [])
        self.assertEqual(self.watch("--stall", "15"), [])

    def test_watch_flags_an_owner_that_never_posted_from_room_start(self):
        self.stall_room()
        run("claim", "--room", self.room, "--as", "wren", "lint", env=self.env)
        self.assertIn('[swarm] wren silent 20 min holding "lint", check it and its worker, '
                      'then post status for THE_BOSS', self.watch("--stall", "15"))

    def test_watch_repeats_a_stall_alert_every_limit(self):
        self.stall_room()
        self.assertEqual(len(self.watch()), 1)
        state = Path(self.root, self.room, "cursors", "managerwatch.stall")
        alerts = json.loads(state.read_text())
        self.assertEqual(list(alerts), ["gauge"])
        state.write_text(json.dumps({"gauge": alerts["gauge"] - 4 * 60}))
        self.assertEqual(self.watch(), [])
        state.write_text(json.dumps({"gauge": alerts["gauge"] - 5 * 60}))
        self.assertIn("gauge silent 12 min", self.watch()[0])

    def test_watch_stall_clears_on_a_new_post(self):
        self.stall_room()
        self.assertEqual(len(self.watch()), 1)
        self.post("gauge", "bench half done")
        self.assertEqual(self.watch(), [])
        state = Path(self.root, self.room, "cursors", "managerwatch.stall")
        self.assertEqual(json.loads(state.read_text()), {})

    def test_watch_default_stall_follows_the_setting(self):
        self.stall_room()
        Path(self.root, "settings.json").write_text(json.dumps({"stall_minutes": 13}))
        self.assertEqual(self.watch(), [])
        Path(self.root, "settings.json").write_text(json.dumps({"stall_minutes": 11}))
        self.assertEqual(len(self.watch()), 1)

    def test_watch_wakes_when_an_owner_crosses_the_limit(self):
        run("claim", "--room", self.room, "--as", "gauge", "bench", env=self.env)
        self.post("gauge", "starting")
        self.assertEqual(self.watch("--stall", "0.05"), [])
        t = time.monotonic()
        r = run("watch", "--room", self.room, "--wait", "20", "--stall", "0.05", env=self.env, timeout=30)
        self.assertLess(time.monotonic() - t, 8)
        self.assertEqual(r.stdout, '[swarm] gauge silent 0 min holding "bench", check it and its worker, '
                                   'then post status for THE_BOSS\n')

    def test_read_wait_bounded(self):
        t = time.monotonic()
        self.assertEqual(self.read("ada", "--wait", "1"), [])
        self.assertLess(time.monotonic() - t, 4)
        p = subprocess.Popen([*CMD, "read", "--room", self.room, "--as", "ada", "--wait", "10"],
                             stdout=subprocess.PIPE, text=True, env=self.env)
        time.sleep(0.5)
        self.post("bix", "ping")
        out, _ = p.communicate(timeout=10)
        self.assertIn("bix: ping", out)

    def test_wait_returns_at_once_while_a_boss_line_has_no_reply(self):
        self.boss_says("@ADA status?")
        self.boss_says("who owns the docs?")
        self.assertEqual(len(self.read("ada")), 3, "both boss lines and one hint")
        self.assertEqual(len(self.read("bix")), 2)
        self.read("manager")
        run("watch", "--room", self.room, "--wait", "0", env=self.env)
        for who, cmd, pending in (("ada", "read", "THE_BOSS: @ADA status?"), ("ada", "read", "THE_BOSS: @ADA status?"),
                                  ("manager", "read", "THE_BOSS: who owns the docs?"),
                                  ("manager", "watch", "THE_BOSS: who owns the docs?")):
            t = time.monotonic()
            r = run(cmd, "--room", self.room, *(["--as", who] if cmd == "read" else []), "--wait", "20", env=self.env)
            self.assertLess(time.monotonic() - t, 5, f"{who} {cmd} blocked with the boss waiting")
            lines = r.stdout.splitlines()
            self.assertEqual(lines[0].partition(" ")[2], pending)
            self.assertIn(f"--as {who} --to THE_BOSS", lines[1])
        t = time.monotonic()
        self.assertEqual(self.read("bix", "--wait", "1"), [], "a boss line for others does not stop bix")
        self.assertGreater(time.monotonic() - t, 0.9)
        self.post("ada", "on it", to="boss")
        self.post("manager", "cog owns the docs")
        self.read("ada")
        self.read("manager")
        for who in ("ada", "manager"):
            t = time.monotonic()
            self.assertEqual(self.read(who, "--wait", "1"), [], f"{who} replied, so the wait blocks again")
            self.assertGreater(time.monotonic() - t, 0.9)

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
        p = swarmlib.spawn([sys.executable, "-c", "import time; time.sleep(30)"], 30)
        try:
            for meta in ({"pid": p.pid, "pgid": p.pid}, {"pid": p.pid, "pgid": p.pid, "started": 1}):
                Path(self.root, self.room, "window.json").write_text(json.dumps(meta))
                r = run("stop", "--room", self.room, env=self.env)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("refused", r.stderr)
                self.assertIsNone(p.poll())
        finally:
            if swarmlib.WINDOWS:
                p.kill()
            else:
                os.killpg(p.pid, signal.SIGTERM)
            p.wait(timeout=5)

    def test_room_log_is_lf_only(self):
        self.post("ada", "one")
        self.boss_says("two")
        self.assertEqual(Path(self.root, self.room, "chat.jsonl").read_bytes().count(b"\r"), 0)

    def test_default_root_is_private_temp(self):
        env = {k: v for k, v in self.env.items() if k != "SWARM_ROOT"}
        code = "import swarmlib; print(swarmlib.root())"
        out = subprocess.run([sys.executable, "-c", code], env=env, cwd=HERE, capture_output=True, text=True,
                             timeout=30).stdout.strip()
        if swarmlib.WINDOWS:
            want = Path(tempfile.gettempdir(), "claude", "swarm")
        else:
            want = Path(f"/tmp/claude-{os.getuid()}/swarm")
        self.assertEqual(Path(out), want)

    def test_post_refuses_em_dashes_and_markdown_outside_code(self):
        em_err = "em dashes are banned in chat; use short separate lines or periods"
        md_err = "no markdown bold or headings in chat; write plain Twitch lines"
        bad = [
            ("one \u2014 two", em_err),
            ("one \u2013 two", em_err),
            ("look **here** now", md_err),
            ("# Heading", md_err),
            ("hey ## section", md_err),
        ]
        for text, want in bad:
            r = run("post", "--room", self.room, "--as", "otter", text, env=self.env)
            self.assertNotEqual(r.returncode, 0, text)
            self.assertIn(f"refused: {want}", r.stderr, text)
        self.assertEqual(self.chat(), [])

        good = [
            "use `a\u2014b` and `# c`",
            "try ``**bold**`` or ``a \u2013 b`` here",
            "check\n```\na \u2014 b\n# heading\n**bold**\n```\nworks",
            "fixed #42 in lines 1\u20133",
            "that fix is 5Head",
        ]
        for text in good:
            r = run("post", "--room", self.room, "--as", "otter", text, env=self.env)
            self.assertEqual((r.returncode, r.stderr), (0, ""), text)
        self.assertEqual(len(self.chat()), len(good))
        self.boss_says("boss \u2014 can still **post** # anything")
        self.assertEqual(len(self.chat()), len(good) + 1)


class TestMacOS(unittest.TestCase):
    @unittest.skipIf(swarmlib.WINDOWS, "requires POSIX alarm")
    def test_watchdog_keeps_pid_and_expires_without_timeout_tool(self):
        script = "import os,time; print(os.getpid(), os.getpgrp(), flush=True); time.sleep(3)"
        with unittest.mock.patch.object(swarmlib, "MACOS", True):
            with swarmlib.spawn([sys.executable, "-c", script], 1, env=dict(os.environ, PATH=""),
                                stdout=subprocess.PIPE, text=True) as proc:
                output, _ = proc.communicate(timeout=5)
                self.assertEqual(output.strip(), f"{proc.pid} {proc.pid}")
                self.assertEqual(proc.returncode, -signal.SIGALRM)

    def test_apple_emoji_uses_native_strike(self):
        import emotes
        with unittest.mock.patch("PIL.ImageFont.truetype") as load:
            emotes.truetype.__wrapped__(emotes.APPLE_EMOJI)
            load.assert_called_once_with(emotes.APPLE_EMOJI, 160)

    def test_finder_reveal_and_folder_fallback(self):
        import chat
        path = Path("/project/a file.py")
        window = chat.Chat.__new__(chat.Chat)
        with (unittest.mock.patch.object(swarmlib, "MACOS", True),
              unittest.mock.patch.object(swarmlib, "WINDOWS", False),
              unittest.mock.patch.object(swarmlib, "spawn") as spawn,
              unittest.mock.patch.dict(os.environ)):
            os.environ.pop("SWARM_OPEN", None)
            spawn.return_value.wait.return_value = 1
            window.reveal(path)
            self.assertEqual([call.args[0] for call in spawn.call_args_list],
                             [["open", "-R", str(path)], ["open", str(path.parent)]])


SHELL_WINDOWS = r"""
$out = @(foreach ($w in (New-Object -ComObject Shell.Application).Windows()) {
  $p = $null; $sel = @(); $focus = $null
  try {
    $p = $w.Document.Folder.Self.Path; $focus = $w.Document.FocusedItem.Path
    if ($env:SWARM_PICK -and $p) { $w.Document.SelectItem($w.Document.Folder.ParseName($env:SWARM_PICK), 1 + 4 + 8 + 16) }
    $items = $w.Document.SelectedItems(); $sel = @(for ($i = 0; $i -lt $items.Count; $i++) { $items.Item($i).Path })
  } catch { $sel = @("!" + $_) }
  if ($env:SWARM_KEEP -and ($env:SWARM_KEEP -split ',') -notcontains [string][int64]$w.HWND) { $w.Quit() }
  [pscustomobject]@{ hwnd = [int64]$w.HWND; url = $w.LocationURL; path = $p; selected = $sel; focused = $focus }
})
ConvertTo-Json -InputObject $out -Compress -Depth 3
"""

SHELL_HANDLERS = r"""
$f = $env:SWARM_PROBE
$out = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*$f*" } |
  ForEach-Object { [pscustomobject]@{ pid = [int]$_.ProcessId; name = $_.Name; seen = $_.CommandLine } })
$out += @(Get-Process | Where-Object { $_.MainWindowTitle -like "*$f*" } |
  ForEach-Object { [pscustomobject]@{ pid = $_.Id; name = $_.ProcessName; seen = $_.MainWindowTitle } })
ConvertTo-Json -InputObject $out -Compress -Depth 3
"""

FINDER_WINDOWS = """
on run argv
  tell application "Finder"
    set out to "#windows " & (count of every Finder window) & linefeed
    repeat with i from (count of every Finder window) to 1 by -1
      try
        set p to URL of (target of Finder window i)
        if (count of argv) > 0 and p starts with item 1 of argv then
          close Finder window i
        else
          set out to out & p & linefeed
        end if
      on error e
        set out to out & "!" & e & linefeed
      end try
    end repeat
  end tell
  return out
end run
"""

FINDER_SELECTION = """
set out to ""
tell application "Finder"
  repeat with f in (get selection)
    set out to out & POSIX path of (f as alias) & linefeed
  end repeat
end tell
return out
"""

# the window server list needs no apple events, names show only with screen recording access
WINDOW_LIST = """
ObjC.import('CoreGraphics')
var all = ObjC.castRefToObject($.CGWindowListCopyWindowInfo(0, 0)), out = []
for (var i = 0; i < all.count; i++) {
  var w = all.objectAtIndex(i), name = w.objectForKey('kCGWindowName')
  out.push({pid: ObjC.unwrap(w.objectForKey('kCGWindowOwnerPID')), owner: ObjC.unwrap(w.objectForKey('kCGWindowOwnerName')),
            name: name.isNil() ? null : ObjC.unwrap(name)})
}
JSON.stringify(out)
"""


class TestRealOpen(unittest.TestCase):
    # the real opener on each os, observed through the shell or finder, never stubbed
    def setUp(self):
        import chat
        patch = unittest.mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("SWARM_OPEN", None)
        self.dir = Path(os.path.realpath(tempfile.mkdtemp(prefix="swarm open ")))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.png = self.dir / "probe image.png"
        from PIL import Image
        Image.new("RGB", (64, 48), (200, 40, 40)).save(self.png, "PNG")
        self.chat = types.SimpleNamespace()
        self.chat.open = lambda path, **kw: chat.Chat.open(self.chat, path, **kw)
        self.reveal = self.clicked

    def clicked(self, path):
        # the window reveals from a daemon thread, so the test does too
        import chat
        thread = threading.Thread(target=chat.Chat.reveal, args=(self.chat, path), daemon=True)
        thread.start()
        return thread

    def odd_names(self):
        # quotes and a subexpression must reach the shell as plain names
        paths = [self.png, self.dir / "it's here.png", self.dir / "$(calc).png"]
        for path in paths[1:]:
            shutil.copy(self.png, path)
        return paths

    def poll(self, probe, what, secs=20):
        deadline = time.monotonic() + secs
        while True:
            ok, seen = probe()
            if ok or time.monotonic() > deadline:
                break
            time.sleep(0.5)
        hwnds = [w["hwnd"] for w in seen if isinstance(w, dict) and "hwnd" in w] if isinstance(seen, list) else []
        print(f"[realopen] {self._testMethodName} dir={self.dir} hwnd={hwnds} {what} ok={ok} seen={seen!r}",
              file=sys.stderr, flush=True)
        self.assertTrue(ok, f"{what} not seen within {secs}s, last={seen!r}")
        return seen

    def same(self, a, b):
        return os.path.normcase(os.path.realpath(str(a).rstrip("/\\") or "/")) == \
            os.path.normcase(os.path.realpath(str(b).rstrip("/\\") or "/"))

    def powershell(self, script, **env):
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                           text=True, timeout=30, env=dict(os.environ, **env))
        if r.returncode:
            return None, f"rc={r.returncode} err={r.stderr.strip()[-400:]}"
        return json.loads(r.stdout or "[]"), None

    def explorer(self, want, selected=None):
        before, err = self.powershell(SHELL_WINDOWS)
        self.assertIsNotNone(before, err)
        keep = ",".join(str(w["hwnd"]) for w in before) or "0"

        def probe():
            wins, err = self.powershell(SHELL_WINDOWS)
            if wins is None:
                return False, err
            hits = [w for w in wins if w["path"] and self.same(w["path"], want)
                    and (selected is None or any(self.same(s, selected) for s in w["selected"] or []))]
            return bool(hits), hits or wins
        self.addCleanup(self.powershell, SHELL_WINDOWS, SWARM_KEEP=keep)
        return probe

    def osascript(self, script, *args):
        r = subprocess.run(["osascript", "-", *args], input=script, capture_output=True, text=True, timeout=15)
        if r.returncode:
            return None, f"rc={r.returncode} err={r.stderr.strip()[-400:]}"
        return [l for l in r.stdout.splitlines() if l], None

    def finder(self, script, want):
        def probe():
            paths, err = self.osascript(script)
            if paths is None:
                return False, err
            paths = [urllib.parse.unquote(p.removeprefix("file://")) for p in paths]
            return any(self.same(p, want) for p in paths), paths
        self.addCleanup(self.osascript, FINDER_WINDOWS, self.dir.as_uri())
        return probe

    def pids(self):
        out = subprocess.run(["ps", "-axo", "pid=,comm="], capture_output=True, text=True, timeout=10).stdout
        return dict(line.strip().split(None, 1) for line in out.splitlines() if line.strip())

    @unittest.skipUnless(swarmlib.WINDOWS, "windows shell")
    def test_windows_open_folder_shows_it_in_explorer(self):
        probe = self.explorer(self.dir)
        self.chat.open(str(self.dir))
        self.poll(probe, "explorer window on the folder")

    @unittest.skipUnless(swarmlib.WINDOWS, "windows shell")
    def test_windows_open_image_starts_its_handler(self):
        stem = self.png.stem
        before, err = self.powershell(SHELL_HANDLERS, SWARM_PROBE=stem)
        self.assertIsNotNone(before, err)
        known = {h["pid"] for h in before}

        def probe():
            found, err = self.powershell(SHELL_HANDLERS, SWARM_PROBE=stem)
            if found is None:
                return False, err
            fresh = [h for h in found if h["pid"] not in known]
            return bool(fresh), fresh
        self.chat.open(str(self.png))
        for h in self.poll(probe, "process or window naming the image"):
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(h["pid"])], capture_output=True, timeout=15)

    @unittest.skipUnless(swarmlib.WINDOWS, "windows shell")
    def test_windows_probe_sees_a_selection_made_through_the_shell(self):
        probe = self.explorer(self.dir, selected=self.png)
        self.chat.open(str(self.dir))
        self.poll(self.explorer(self.dir), "explorer window on the folder")
        self.powershell(SHELL_WINDOWS, SWARM_PICK=self.png.name)
        self.poll(probe, "selection made through the shell")

    @unittest.skipUnless(swarmlib.WINDOWS, "windows shell")
    def test_windows_reveal_selects_file_in_its_folder(self):
        calc = "@(Get-Process -Name calc, CalculatorApp, win32calc -ErrorAction SilentlyContinue).Count"
        before, err = self.powershell(calc)
        for path in self.odd_names():
            probe = self.explorer(self.dir, selected=path)
            self.reveal(path)
            self.poll(probe, f"explorer window with {path.name} selected")
        self.assertEqual(self.powershell(calc), (before, err), "a file name ran a command")

    @unittest.skipUnless(swarmlib.WINDOWS, "windows shell")
    def test_windows_reveal_hidden_file_leaves_its_folder_open(self):
        # explorer never lists a hidden file, so the deadline passes with the folder already open
        import ctypes
        self.assertTrue(ctypes.windll.kernel32.SetFileAttributesW(str(self.png), 2), "hide the file")
        probe = self.explorer(self.dir)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            thread = self.reveal(self.png)
            thread.join(30)
        self.assertFalse(thread.is_alive(), "reveal still running after 30s")
        print(err.getvalue(), file=sys.stderr, end="", flush=True)
        self.assertRegex(err.getvalue(), r"\[chat\] open kind=file .* with=powershell code=3\b")
        self.assertNotIn("with=startfile", err.getvalue())
        self.poll(probe, "explorer window on the folder after the deadline")

    @unittest.skipUnless(swarmlib.WINDOWS, "windows shell")
    def test_windows_reveal_missing_file_opens_its_folder(self):
        probe = self.explorer(self.dir)
        self.reveal(self.dir / "gone.png")
        self.poll(probe, "explorer window on the parent folder")

    @unittest.skipUnless(swarmlib.MACOS, "finder")
    def test_macos_open_image_shows_it_in_its_viewer(self):
        known = self.pids()
        handlers = {}

        def probe():
            fresh = {pid: comm for pid, comm in self.pids().items() if pid not in known}
            r = subprocess.run(["osascript", "-l", "JavaScript", "-e", WINDOW_LIST], capture_output=True, text=True,
                               timeout=15)
            wins = json.loads(r.stdout) if r.returncode == 0 else []
            titled = [w for w in wins if self.png.name in (w["name"] or "")]
            held = {}
            for pid in fresh:
                out = subprocess.run(["lsof", "-Fn", "-p", pid], capture_output=True, text=True, timeout=10).stdout
                if str(self.png) in out:
                    held[pid] = fresh[pid]
            handlers.update(held, **{str(w["pid"]): w["owner"] for w in titled if str(w["pid"]) not in known})
            owners = sorted({f"{w['owner']}:{w['name']}" for w in wins if str(w["pid"]) in fresh})
            return bool(titled or held), {"titled": titled, "held": held, "new_windows": owners,
                                          "err": r.stderr.strip()[-300:]}

        def close():
            for pid, comm in handlers.items():
                print(f"[realopen] kill pid={pid} comm={comm}", file=sys.stderr, flush=True)
                os.kill(int(pid), signal.SIGTERM)
        self.addCleanup(close)
        self.chat.open(str(self.png))
        self.poll(probe, "window or open file naming the image")

    @unittest.skipUnless(swarmlib.MACOS, "finder")
    def test_macos_open_folder_shows_it_in_finder(self):
        probe = self.finder(FINDER_WINDOWS, self.dir)
        self.chat.open(str(self.dir))
        self.poll(probe, "finder window on the folder")

    @unittest.skipUnless(swarmlib.MACOS, "finder")
    def test_macos_reveal_selects_file_in_finder(self):
        for path in self.odd_names():
            probe = self.finder(FINDER_SELECTION, path)
            self.reveal(path)
            self.poll(probe, f"finder selection of {path.name}")

    @unittest.skipUnless(swarmlib.MACOS, "finder")
    def test_macos_reveal_missing_file_opens_its_folder(self):
        probe = self.finder(FINDER_WINDOWS, self.dir)
        self.reveal(self.dir / "gone.png")
        self.poll(probe, "finder window on the parent folder")


PORTAL_BIN = next((p for p in ("/usr/lib/xdg-desktop-portal", "/usr/libexec/xdg-desktop-portal") if os.path.exists(p)), "")

FAKE_DESKTOP = """
import json, sys
from pathlib import Path
from gi.repository import Gio, GLib
XML = '''<node>
<interface name="org.freedesktop.FileManager1">
<method name="ShowItems"><arg type="as" direction="in"/><arg type="s" direction="in"/></method>
<method name="ShowFolders"><arg type="as" direction="in"/><arg type="s" direction="in"/></method>
</interface>
<interface name="org.freedesktop.impl.portal.AppChooser">
<method name="ChooseApplication"><arg type="o" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="u" direction="out"/><arg type="a{sv}" direction="out"/></method>
<method name="UpdateChoices"><arg type="o" direction="in"/><arg type="as" direction="in"/></method>
</interface>
<interface name="org.freedesktop.impl.portal.FileChooser">
<method name="OpenFile"><arg type="o" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="u" direction="out"/><arg type="a{sv}" direction="out"/></method>
</interface></node>'''
def call(conn, sender, path, iface, method, args, invocation):
    if iface.endswith("FileChooser"):
        # the answer file holds the seconds the user takes and the uri they pick, cancel or other
        _, _, parent, title, opts = args.unpack()
        with open(Path(sys.argv[1]).with_name("chooser.log"), "a") as f:
            f.write(json.dumps({"parent": parent, "title": title, "filters": opts.get("filters"),
                                "current": opts.get("current_filter")}) + "\\n")
        delay, answer = Path(sys.argv[1]).with_name("answer").read_text().split()
        result = {"cancel": (1, {}), "other": (2, {})}.get(answer, (0, {"uris": GLib.Variant("as", [answer])}))
        reply = lambda: invocation.return_value(GLib.Variant("(ua{sv})", result))
        return GLib.timeout_add_seconds(int(delay), reply) if int(delay) else reply()
    if method == "ChooseApplication":
        with open(Path(sys.argv[1]).with_name("parents.log"), "a") as f:
            f.write(args.unpack()[2] + "\\n")
    with open(sys.argv[1], "a") as f:
        f.write(method + " " + " ".join(next(a for a in args.unpack() if isinstance(a, list))) + "\\n")
    if method != "ChooseApplication":
        return invocation.return_value(None)
    cancel = "cancel" in args.unpack()[4]["filename"]
    invocation.return_value(GLib.Variant("(ua{sv})", (1, {}) if cancel else (0, {"choice": GLib.Variant("s", "fake-two")})))
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
node = Gio.DBusNodeInfo.new_for_xml(XML)
bus.register_object("/org/freedesktop/FileManager1", node.interfaces[0], call)
bus.register_object("/org/freedesktop/portal/desktop", node.interfaces[1], call)
bus.register_object("/org/freedesktop/portal/desktop", node.interfaces[2], call)
Gio.bus_own_name_on_connection(bus, sys.argv[2], 0, None, None)
GLib.MainLoop().run()
"""


@unittest.skipUnless(sys.platform.startswith("linux"), "the desktop portal is linux only")
class TestPortal(unittest.TestCase):
    # a private session bus with the real xdg-desktop-portal, activated on the first call
    def setUp(self):
        self.assertTrue(PORTAL_BIN, "xdg-desktop-portal is not installed")
        gi = subprocess.run(["/usr/bin/python3", "-c", "import gi"], capture_output=True, text=True, timeout=10)
        self.assertEqual(gi.returncode, 0, f"/usr/bin/python3 has no gi: {gi.stderr}")
        self.root = Path(tempfile.mkdtemp(prefix="swarm-portal-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        for d in ("home", "data/applications", "config", "cache", "run", "share", "svc", "bin",
                  "empty", "portals"):
            (self.root / d).mkdir(parents=True)
        for d in ("mime", "glib-2.0"):
            (self.root / "share" / d).symlink_to(f"/usr/share/{d}")
        # the portal offers OpenURI only with an app chooser backend, this one records that it was asked
        (self.root / "portals/fake.portal").write_text(
            "[portal]\nDBusName=org.freedesktop.impl.portal.desktop.fake\n"
            "Interfaces=org.freedesktop.impl.portal.AppChooser;org.freedesktop.impl.portal.FileChooser;\n")
        (self.root / "portals/portals.conf").write_text("[preferred]\ndefault=fake\n")
        (self.root / "run").chmod(0o700)
        self.opened = self.root / "opened.log"
        record = f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {self.opened}\n"
        self.parents = self.root / "parents.log"
        # the portal hands its parent_window to the app it launches
        self.script("bin/record", record + f"printf '%s\\n' \"$PARENT_WINDOW_ID\" >> {self.parents}\n")
        self.script("bin/xdg-open", record.replace("$*", "xdg-open $*"))
        for app, tag in (("fake-open", ""), ("fake-two", "two ")):
            (self.root / f"data/applications/{app}.desktop").write_text(
                f"[Desktop Entry]\nType=Application\nName={app}\nExec={self.root}/bin/record {tag}%f\n")
        # one app for pictures and folders, two for text so the portal asks its chooser
        (self.root / "config/mimeapps.list").write_text(
            "[Default Applications]\nimage/png=fake-open.desktop\ninode/directory=fake-open.desktop\n"
            "[Added Associations]\nimage/png=fake-open.desktop\ninode/directory=fake-open.desktop\n"
            "text/plain=fake-open.desktop;fake-two.desktop\n")
        self.shown = self.root / "shown.log"
        (self.root / "fake.py").write_text(FAKE_DESKTOP)
        self.env = {"PATH": f"{self.root}/bin:/usr/bin:/bin", "HOME": f"{self.root}/home",
                    "XDG_DATA_HOME": f"{self.root}/data", "XDG_CONFIG_HOME": f"{self.root}/config",
                    "XDG_CACHE_HOME": f"{self.root}/cache", "XDG_RUNTIME_DIR": f"{self.root}/run",
                    "XDG_DATA_DIRS": f"{self.root}/share", "XDG_CONFIG_DIRS": f"{self.root}/empty",
                    "XDG_DESKTOP_PORTAL_DIR": f"{self.root}/portals", "XDG_CURRENT_DESKTOP": "none",
                    "G_MESSAGES_DEBUG": "all", "KDE_DEBUG": "1", "LANG": "C.UTF-8"}
        self.folder = self.root / "a folder"
        self.folder.mkdir()
        self.png = self.folder / "a picture.png"
        self.png.write_bytes(bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                                           "0000000d4944415478da63f8ffff3f0005fe02fea7d6a4530000000049454e44ae426082"))

    def script(self, name, text):
        (self.root / name).write_text(text)
        (self.root / name).chmod(0o755)

    def bus(self, portal=True, file_manager=True):
        svc = self.root / "svc"
        self.status = self.root / "portal.status"
        if portal:
            # a wrapper keeps the activated portal's pid and exit status
            self.script("portal.sh", f"#!/bin/sh\nulimit -c 0\n{PORTAL_BIN} --verbose &\necho $! > {self.root}/portal.pid\n"
                                     f"wait $!\necho $? > {self.status}\n")
            (svc / "portal.service").write_text(f"[D-BUS Service]\nName=org.freedesktop.portal.Desktop\n"
                                                f"Exec={self.root}/portal.sh\n")
        names = ["org.freedesktop.impl.portal.desktop.fake"] + ["org.freedesktop.FileManager1"] * file_manager
        for name in names:
            (svc / f"{name}.service").write_text(f"[D-BUS Service]\nName={name}\n"
                                                 f"Exec=/usr/bin/python3 {self.root}/fake.py {self.shown} {name}\n")
        conf = self.root / "bus.conf"
        conf.write_text(f"<busconfig><type>session</type><listen>unix:tmpdir={self.root}/run</listen>"
                        f"<auth>EXTERNAL</auth><servicedir>{svc}</servicedir><policy context='default'>"
                        "<allow send_destination='*' eavesdrop='true'/><allow eavesdrop='true'/><allow own='*'/>"
                        "</policy></busconfig>")
        self.buslog = self.root / "bus.log"
        with open(self.buslog, "w") as err:
            daemon = subprocess.Popen(["timeout", "--foreground", "60", "dbus-daemon", "--nofork", f"--config-file={conf}",
                                       "--print-address=1"], stdout=subprocess.PIPE, stderr=err, text=True,
                                      env=self.env, start_new_session=True)
        self.addCleanup(self.stop, daemon, portal)
        ready, _, _ = select.select([daemon.stdout], [], [], 10)
        self.assertTrue(ready, "dbus-daemon printed no address in 10s")
        address = daemon.stdout.readline().strip()
        env = unittest.mock.patch.dict(os.environ, self.env | {"DBUS_SESSION_BUS_ADDRESS": address}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def stop(self, daemon, portal):
        # the portal must outlive every call and leave on its own once the bus goes
        daemon.terminate()
        daemon.wait(10)
        daemon.stdout.close()
        try:
            if portal:
                wait_for(self.status.exists, 10, "portal exit status")
                # glib raises SIGTERM in the portal itself when its bus closes, an abort would read 134
                self.assertEqual(self.status.read_text().strip(), "143", self.buslog.read_text()[-3000:])
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(daemon.pid, signal.SIGTERM)

    def portal_alive(self):
        pid = int((self.root / "portal.pid").read_text())
        self.assertTrue(Path(f"/proc/{pid}").exists(), f"portal pid={pid} gone: {self.buslog.read_text()[-3000:]}")
        self.assertEqual(self.owned("org.freedesktop.portal.Desktop"), "(true,)")

    def owned(self, name):
        out = subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus", "--object-path",
                              "/org/freedesktop/DBus", "--method", "org.freedesktop.DBus.NameHasOwner", name],
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip()

    def chat(self):
        import chat
        window = chat.Chat.__new__(chat.Chat)
        err = unittest.mock.patch("sys.stderr", new_callable=io.StringIO)
        self.log = err.start()
        self.addCleanup(err.stop)
        return window

    def lines(self, path):
        return path.read_text().splitlines() if path.exists() else []

    def test_reveal_selects_the_file_through_a_cold_portal(self):
        self.bus()
        window = self.chat()
        self.assertEqual(self.owned("org.freedesktop.portal.Desktop"), "(false,)", "portal starts cold")
        window.reveal(self.png)
        wait_for(lambda: self.lines(self.shown), 10, "ShowItems")
        self.assertEqual(self.lines(self.shown), [f"ShowItems {self.png.as_uri()}"])
        self.assertIn(f"[chat] open kind=portal method=OpenDirectory path={self.png} code=0\n", self.log.getvalue())
        time.sleep(1)
        self.assertEqual(self.lines(self.opened), [], "nothing else opens")
        self.portal_alive()

    def test_reveal_without_a_file_manager_opens_the_folder_through_the_portal(self):
        self.bus(file_manager=False)
        window = self.chat()
        window.reveal(self.png)
        wait_for(lambda: self.lines(self.opened), 10, "folder opened")
        time.sleep(1)
        self.assertEqual(self.lines(self.opened), [str(self.folder)])
        self.assertIn(f"[chat] open kind=portal method=OpenDirectory path={self.png} code=0\n", self.log.getvalue())
        self.assertIn("No org.freedesktop.FileManager1 available", self.buslog.read_text())
        self.portal_alive()

    def test_open_hands_pictures_and_folders_to_the_default_app(self):
        self.bus()
        window = self.chat()
        window.open(str(self.png))
        wait_for(lambda: self.lines(self.opened), 10, "picture opened")
        window.open(str(self.folder))
        wait_for(lambda: len(self.lines(self.opened)) == 2, 10, "folder opened")
        time.sleep(1)
        self.assertEqual(self.lines(self.opened), [str(self.png), str(self.folder)])
        self.assertEqual(self.lines(self.shown), [])
        for path in (self.png, self.folder):
            self.assertIn(f"[chat] open kind=portal method=OpenFile path={path} code=0\n", self.log.getvalue())
        window.open("https://example.com/a")
        wait_for(lambda: len(self.lines(self.opened)) == 3, 10, "link opened")
        self.assertEqual(self.lines(self.opened)[2:], ["xdg-open https://example.com/a"], "links skip the portal")
        self.assertNotIn("kind=portal method=OpenFile path=https:", self.log.getvalue())
        self.portal_alive()

    def test_the_chooser_answers_without_a_second_opener(self):
        # the pick lands after the call returned, a cancel opens nothing at all
        self.bus()
        window = self.chat()
        picked, cancelled = self.folder / "notes.txt", self.folder / "cancel.txt"
        for path in (picked, cancelled):
            path.write_text("hi\n")
            window.open(str(path))
            asked = len(self.lines(self.shown)) + 1
            wait_for(lambda: len(self.lines(self.shown)) == asked, 10, f"chooser for {path.name}")
        wait_for(lambda: self.lines(self.opened), 10, "picked app opens")
        time.sleep(2)
        self.assertEqual(self.lines(self.shown), ["ChooseApplication fake-open fake-two"] * 2)
        self.assertEqual(self.lines(self.opened), [f"two {picked}"])
        for path in (picked, cancelled):
            self.assertIn(f"[chat] open kind=portal method=OpenFile path={path} code=0\n", self.log.getvalue())
        self.portal_alive()

    def run_tk(self, script, *args):
        # tk runs in its own process on a private display, the parent it names must be a real toplevel
        with gui_display() as display, open(self.root / "tk.err", "w") as err:
            r = subprocess.run([sys.executable, "-c", script, *map(str, args)], stdout=subprocess.PIPE, stderr=err,
                               text=True, timeout=60, cwd=HERE, env=gui_env(str(self.root), display))
        err = (self.root / "tk.err").read_text()
        self.assertEqual(r.returncode, 0, err[-3000:])
        got = json.loads(r.stdout.splitlines()[-1])
        self.assertRegex(got["toplevel"], r"^x11:[0-9a-f]+$")
        return got, err

    def test_open_and_reveal_name_the_chat_window_to_the_portal(self):
        self.bus(file_manager=False)
        notes = self.folder / "notes.txt"
        notes.write_text("hi\n")
        got, err = self.run_tk(PORTAL_PARENT, self.png, notes, self.opened)
        # three launched apps and the app chooser
        self.assertEqual(got["parent"], got["toplevel"])
        self.assertEqual(self.lines(self.parents), [got["toplevel"]] * 4, err[-2000:])
        self.portal_alive()

    def browse(self, answer, delay=0):
        (self.root / "answer").write_text(f"{delay} {answer}")
        return self.run_tk(PORTAL_BROWSE, self.root / "old.png")

    def asked(self):
        return [json.loads(line) for line in self.lines(self.root / "chooser.log")]

    def test_browse_picks_the_avatar_in_the_portal_file_chooser(self):
        self.bus()
        # a pick long after the call returned still lands
        picked = self.folder / "my pïc.png"
        got, err = self.browse(picked.as_uri(), delay=30)
        self.assertEqual(got["path"], str(picked))
        self.assertEqual(got["tk"], [], "no tk dialog once the portal answers")
        png, every = ["PNG images", [[0, "*.png"]]], ["All files", [[0, "*"]]]
        self.assertEqual([{**a, "title": None} for a in self.asked()],
                         [{"parent": got["toplevel"], "title": None, "filters": [png, every], "current": png}])
        self.assertIn(f"[chat] browse kind=portal key=boss_clanker_image code=0 path={picked}\n", err)
        self.portal_alive()

    def test_browse_cancel_in_the_portal_keeps_the_path_and_opens_no_tk_dialog(self):
        self.bus()
        got, err = self.browse("cancel")
        self.assertEqual((got["path"], got["tk"]), (str(self.root / "old.png"), []))
        self.assertEqual(len(self.asked()), 1)
        self.assertIn("[chat] browse kind=portal key=boss_clanker_image code=1 path=\n", err)
        self.portal_alive()

    def test_browse_falls_back_to_the_tk_dialog_when_the_portal_fails_the_pick(self):
        self.bus()
        got, err = self.browse("other")
        self.assertEqual((got["path"], len(self.asked())), ("/from/tk.png", 1))
        self.assertEqual(got["tk"], [[["PNG images", "*.png"], ["All files", "*"]]])
        self.assertIn("[chat] browse kind=portal key=boss_clanker_image code=2 path= why=", err)
        self.assertIn("[chat] browse kind=tk key=boss_clanker_image path=/from/tk.png\n", err)
        self.portal_alive()

    def test_window_id_without_a_display_is_empty(self):
        # a display xlib cannot open must not take the chat window down
        probe = ("import chat, types\nwin = types.SimpleNamespace(tk=types.SimpleNamespace(call=lambda *a: 'x11'),"
                 " winfo_screen=lambda: ':4242.0', winfo_id=lambda: 1)\nprint(repr(chat.window_id(win)))")
        r = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=30, cwd=HERE)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "''"), r.stderr[-2000:])

    def test_browse_without_a_portal_falls_back_to_the_tk_dialog(self):
        self.bus(portal=False)
        got, err = self.browse("cancel")
        self.assertEqual(got["path"], "/from/tk.png")
        self.assertEqual(got["tk"], [[["PNG images", "*.png"], ["All files", "*"]]])
        self.assertEqual(self.asked(), [])
        self.assertIn("[chat] browse kind=portal key=boss_clanker_image code=3 path= why=", err)
        self.assertIn("ServiceUnknown", err)
        self.assertIn("[chat] browse kind=tk key=boss_clanker_image path=/from/tk.png\n", err)

    def test_upload_image_uses_portal_file_chooser(self):
        self.bus()
        picked = self.folder / "upload.png"
        from PIL import Image
        Image.new("RGB", (32, 24), "green").save(picked)
        (self.root / "answer").write_text(f"0 {picked.as_uri()}")
        got, err = self.run_tk(PORTAL_UPLOAD, self.root)
        self.assertEqual((got["attached"], got["tk"]), ([32, 24], []))
        imgs = ["Images", [[0, g] for g in ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.gif", "*.bmp")]]
        every = ["All files", [[0, "*"]]]
        self.assertEqual(self.asked(), [{"parent": got["toplevel"], "title": "Attach image",
                                         "filters": [imgs, every], "current": imgs}])
        self.assertIn(f"[chat] browse kind=portal key=attach_image code=0 path={picked}\n", err)
        self.portal_alive()

    def test_no_portal_falls_back_to_file_manager_then_xdg_open(self):
        self.bus(portal=False, file_manager=False)
        window = self.chat()
        window.reveal(self.png)
        window.open(str(self.png))
        wait_for(lambda: len(self.lines(self.opened)) == 2, 20, "fallback opens")
        self.assertEqual(sorted(self.lines(self.opened)), [f"xdg-open {self.folder}", f"xdg-open {self.png}"])
        log = self.log.getvalue()
        for method in ("OpenDirectory", "OpenFile"):
            self.assertIn(f"[chat] open kind=portal method={method} path={self.png} code=1 why=Error: "
                          "GDBus.Error:org.freedesktop.DBus.Error.ServiceUnknown", log)
        self.assertIn(f"[chat] open kind=file path={self.png} with=gdbus code=1", log)


class TestCommand(unittest.TestCase):
    def shell(self, msystem):
        patch = unittest.mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("MSYSTEM", None)
        if msystem:
            os.environ["MSYSTEM"] = msystem

    def test_posix_path_with_space_round_trips(self):
        for msystem in ("", "MINGW64"):
            self.shell(msystem)
            for frozen in (False, True):
                cmd = swarmlib.command("/opt/swarm chat/it's/swarm", frozen, windows=False)
                self.assertEqual(shlex.split(cmd), ["/opt/swarm chat/it's/swarm"])
                # single quotes so the shell leaves $b alone
                self.assertEqual(swarmlib.command("/opt/a $b/swarm", frozen, windows=False), "'/opt/a $b/swarm'")

    def test_powershell_exe_uses_the_call_operator(self):
        self.shell("")
        self.assertEqual(swarmlib.command("C:/path to/swarm.exe", True, windows=True), '& "C:/path to/swarm.exe"')

    def test_powershell_source_runs_through_python(self):
        self.shell("")
        self.assertEqual(swarmlib.command("C:/path to/swarm", False, windows=True), 'python "C:/path to/swarm"')

    def test_git_bash_exe_is_a_bash_quoted_path(self):
        self.shell("MINGW64")
        cmd = swarmlib.command("C:/path to/it's/swarm.exe", True, windows=True)
        self.assertEqual(shlex.split(cmd), ["C:/path to/it's/swarm.exe"])
        self.assertEqual(swarmlib.command("C:/path to/$b/swarm.exe", True, windows=True), "'C:/path to/$b/swarm.exe'")

    def test_git_bash_source_runs_through_python(self):
        self.shell("MINGW64")
        # bash would expand $b inside double quotes
        self.assertEqual(swarmlib.command("C:/path to/$b/swarm", False, windows=True), "python 'C:/path to/$b/swarm'")

    def test_start_and_protocol_print_a_spaced_install_quoted(self):
        root = tempfile.mkdtemp(prefix="swarm-test-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        install = Path(root, "swarm chat")
        install.mkdir()
        src = Path(CMD[-1])
        for f in [src, *([] if os.environ.get("SWARM_EXE") else src.parent.glob("*.py"))]:
            shutil.copy2(f, install)
        exe = str(install / src.name)
        env = dict(os.environ, SWARM_ROOT=root)
        call = lambda *args: subprocess.run([*CMD[:-1], exe, *args], capture_output=True, text=True, env=env,
                                            timeout=30)
        start = call("start", "--room", "q", "--no-window")
        self.assertEqual(start.returncode, 0, start.stderr)
        proto = call("protocol", "--room", "q", "--as", "otter")
        self.assertEqual(proto.returncode, 0, proto.stderr)
        lines = re.findall(r"^(?:post|read|end): +(.*)", start.stdout, re.M) + \
            re.findall(r"^  (?:post|read|claims): (.*?)(?:   \(|$)", proto.stdout, re.M)
        self.assertEqual(len(lines), 6, start.stdout + proto.stdout)
        want = Path(exe).resolve().as_posix()
        for line in lines:
            if swarmlib.WINDOWS:
                self.assertTrue(line.startswith(swarmlib.command(want, bool(os.environ.get("SWARM_EXE"))) + " "), line)
            else:
                self.assertEqual(shlex.split(line)[0], want, line)


class TestProtocol(RoomCase):
    def protocol(self, *extra, **cfg):
        conf = Path(self.root, "settings.json")
        conf.write_text(json.dumps(cfg))
        return run("protocol", "--room", self.room, "--as", "otter", *extra, env=dict(self.env, SWARM_CONFIG=str(conf)))

    def test_prints_filled_block(self):
        r = self.protocol()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("you are otter in room t", r.stdout)
        self.assertIn("post --room t --as otter", r.stdout)
        self.assertIn("about one message in 3 carries an emote", r.stdout)
        self.assertIn("personality temperature is 0.5", r.stdout)
        for want in ("never doubled", "KappaPride", '"Kappa," and "(LUL)"', '"@NAME text"', "crop",
                     "setsid timeout", '-- "brief"', "--resume UUID", "codex exec resume", "report file",
                     "`swarm read --wait 30`", "one read per tool call", "before anything else",
                     "put @manager on anything it must act on"):
            self.assertIn(want, r.stdout)
        self.assertNotRegex(r.stdout, r"CALLSIGN|--room ROOM|\{\w+\}")
        self.assertLessEqual(len(r.stdout.splitlines()), 50)

    def test_default_workers_stay_for_signoff(self):
        out = self.protocol().stdout
        for phrase in ("at most 3 at a time", "ask for feedback", "one message in 3 is banter",
                       "one message in 3 carries an emote", "60 rounds", "sign off in your own voice"):
            self.assertIn(phrase, out)
        self.assertLess(out.index("60 rounds"), out.index("sign off in your own voice"))

    def test_follows_settings_and_temperature(self):
        r = self.protocol("--temperature", "0.9", emote_every=7, banter_every=4, max_subagents=2)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("about one message in 7 carries an emote", r.stdout)
        self.assertIn("one message in 4 is banter", r.stdout)
        self.assertIn("at most 2 at a time", r.stdout)
        self.assertIn("personality temperature is 0.9", r.stdout)

    def test_all_hands_on_work_is_delegated(self):
        out = self.protocol().stdout
        flat = " ".join(out.split())
        self.assertRegex(out, r'(?m)^ *codex exec -s workspace-write -o W\.md --json -- "brief" > W\.jsonl')
        for want in ("You only read, post, brief, review and merge", "even a one-line diff or a suite run,",
                     "Can't launch? Tell @manager and wait for its decision",
                     "and ends. It never posts in the room", "you read the report and post for it",
                     "only the tests they touched", "a full suite needs a go from @manager",
                     "replies may reach the manager"):
            self.assertIn(want, flat)
        for gone in ("heads-down", "-suffix", "result line as"):
            self.assertNotIn(gone, flat)
        self.assertNotIn("First choice", self.protocol(nested_subagents=False).stdout)

    def test_workers_report_progress_and_never_wait_in_silence(self):
        flat = " ".join(self.protocol(stall_minutes=7).stdout.split())
        for want in ('--session-id UUID --output-format stream-json --verbose -- "brief" > W.jsonl 2> W.err &',
                     'codex exec -s workspace-write -o W.md --json -- "brief" > W.jsonl',
                     'gemini --approval-mode yolo -p "brief" --output-format stream-json > W.jsonl 2> W.err &',
                     'agy -p --mode auto --output-format stream-json "brief" > W.jsonl 2> W.err &',
                     '--resume ID -p "..."',
                     "Brief in one screen: goal, ETA,", "tail W.jsonl", "progress note at least every 7 min",
                     "steered (resume) or stopped by its pgid, never waited on in silence"):
            self.assertIn(want, flat)
        self.assertNotIn("--output-format json ", flat)

    def test_sign_off_only_after_claims_and_workers_are_done(self):
        flat = " ".join(self.protocol().stdout.split())
        release = f'{PRINTED} release --room t --as otter "task"'
        self.assertIn(f"The 60 rounds count only after your claims are released ({release}) and no worker of yours "
                      "runs", flat)
        self.assertIn("Never sign off holding an open claim or a running worker", flat)
        self.assertLess(flat.index(release), flat.index("sign off in your own voice"))

    def test_toggled_sections_drop_out(self):
        on = self.protocol().stdout
        self.assertIn("own git worktree", on)
        self.assertIn("ask for feedback", on)
        self.assertIn("is banter", on)
        off = self.protocol(nested_subagents=False, social=False, banter=False).stdout
        self.assertNotIn("own git worktree", off)
        self.assertNotIn("ask for feedback", off)
        self.assertNotIn("is banter", off)
        self.assertIn("carries an emote", off)
        self.assertIn("you are otter in room t", off)

    def test_names_the_boss_by_setting(self):
        self.assertIn("--to THE_BOSS", self.protocol().stdout)
        out = self.protocol(boss_name="Chief_9").stdout
        self.assertIn("@Chief_9 outranks everything", out)
        self.assertIn("--to Chief_9", out)
        self.assertIn("Answer @Chief_9 first", out)
        self.assertNotIn("THE_BOSS", out)

    def test_names_no_client_specific_tool(self):
        out = self.protocol().stdout
        for name in ("SendMessage", "Agent tool", "Bash tool", "run_in_background", "Workflow", "invoke_subagent"):
            self.assertNotIn(name, out)

    def test_refuses_missing_room_and_bad_temperature(self):
        r = run("protocol", "--room", "nope", "--as", "otter", env=self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused: no room 'nope'", r.stderr)
        self.assertEqual(r.stdout, "")
        r = self.protocol("--temperature", "1.5")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused: temperature 1.5", r.stderr)

    def test_twitch_cadence_and_style_rules(self):
        out = self.protocol().stdout
        flat = " ".join(out.split())
        self.assertLessEqual(len(out.splitlines()), 50)
        for want in (
            "2 to 10 word bursts",
            "fragments ok",
            "two quick posts over one dense paragraph",
            "Great catch!",
            "em dashes",
            "markdown",
            "that fix is 5Head",
            "regex on URLs monkaS",
            "Pog -> Clap",
            "NotLikeThis -> Sadge/monkaS",
            "5Head -> Clap",
        ):
            self.assertIn(want, flat)


TWITCH_GLOBALS = [{"provider": 0, "code": "NewGlobal", "urls": [
    {"url": "https://static-cdn.jtvnw.net/emoticons/v2/emotesv2_abc/default/light/1.0"}]},
    {"provider": 0, "code": "Kappa", "urls": [
        {"url": "https://static-cdn.jtvnw.net/emoticons/v2/123/default/light/1.0"}]}]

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


def tiny_image(path, colour, frames=1, durations=None, size=28):
    from PIL import Image
    imgs = [Image.new("RGBA", (size, size), (colour[0], colour[1], (colour[2] + 60 * i) % 256, 255)) for i in range(frames)]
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

    def test_offline_uses_stale_index_and_cached_images_only(self):
        fetch = unittest.mock.Mock(side_effect=AssertionError("network access"))
        self.em.save_index(self.dir, {"ts": 1, "providers": {"twitch": {"NewCode": ["u", False]}}})
        cached = self.em.image_path(self.dir, "u")
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(b"cached")
        with unittest.mock.patch.dict(os.environ, SWARM_OFFLINE="1"):
            self.assertIn("NewCode", self.em.load_index(self.dir, fetch))
            self.assertEqual(self.em.image_file(self.dir, "u", fetch), cached)
            self.assertIsNone(self.em.image_file(self.dir, "missing", fetch))
        fetch.assert_not_called()

    def test_twitch_smileys_are_emotes(self):
        for code in (":)", ";)", ":D", "<3", "B)", ":P", ";P", "o_O", ":\\"):
            self.assertIn(code, self.em.TWITCH, code)
        got = self.em.tokenize("nice ;) <3", set(self.em.TWITCH))
        self.assertEqual(got, [("nice ", False), (";)", True), (" ", False), ("<3", True)])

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

    def test_emoji_split_sequences_as_one(self):
        split = self.em.emoji_split
        fam, thumb, flag, key = "\U0001F468\u200D\U0001F469\u200D\U0001F467", "\U0001F44D\U0001F3FD", "\U0001F1F3\U0001F1F4", "1\uFE0F\u20E3"
        self.assertEqual(split("hi \U0001F600"), [("hi ", False), ("\U0001F600", True)])
        self.assertEqual(split(fam + thumb), [(fam, True), (thumb, True)])
        self.assertEqual(split(f"go {flag}!"), [("go ", False), (flag, True), ("!", False)])
        self.assertEqual(split(f"press {key} now"), [("press ", False), (key, True), (" now", False)])
        self.assertEqual(split("plain text, (c) 1 # 2"), [("plain text, (c) 1 # 2", False)])
        self.assertEqual(split("\u00A9 \u2764 \u2764\uFE0F\u2705"), [("\u00A9 \u2764 ", False), ("\u2764\uFE0F", True),
                                                                   ("\u2705", True)])
        self.assertEqual(split("(\U0001F600), Kappa\U0001F525 :tf:"),
                         [("(", False), ("\U0001F600", True), ("), Kappa", False), ("\U0001F525", True), (" :tf:", False)])
        self.assertEqual(split(""), [])

    def test_emoji_renders_in_colour_from_the_system_font(self):
        from PIL import Image
        font = self.em.emoji_font()
        self.assertIsNotNone(font, "no colour emoji font on this machine")
        basic = ("\U0001F600", "\U0001F469\u200D\U0001F4BB")
        for seq in (*basic, "\U0001F1F3\U0001F1F4", "1\uFE0F\u20E3"):
            if seq not in basic and (swarmlib.WINDOWS or swarmlib.MACOS):
                # some system fonts need the cached fallback for flags and keycaps
                path = self.em.image_path(self.dir, self.em.twemoji_url(seq))
                path.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGBA", (72, 72), (250, 200, 0, 255)).save(path, "PNG")
                im = self.em.emoji_frames(seq, 28, self.dir, font)[0][0]
            else:
                im = self.em.render_emoji(seq, 28, font)
            self.assertEqual((im.mode, im.size), ("RGBA", (28, 28)), seq)
            hsv = im.convert("RGB").convert("HSV").get_flattened_data()
            alpha = im.getchannel("A").get_flattened_data()
            vivid = sum(1 for (_, sat, val), a in zip(hsv, alpha) if a > 200 and sat > 120 and val > 120)
            self.assertGreater(vivid, 28 * 28 // 10, seq)
        with self.assertRaises(ValueError):
            self.em.render_emoji("\U0001F650", 28, font)

    def test_twemoji_url(self):
        url = self.em.twemoji_url
        base = "https://cdn.jsdelivr.net/gh/jdecked/twemoji@v17.0.3/assets/72x72/"
        self.assertEqual(url("\U0001F600"), base + "1f600.png")
        self.assertEqual(url("\u2764\uFE0F"), base + "2764.png")
        self.assertEqual(url("1\uFE0F\u20E3"), base + "31-20e3.png")
        self.assertEqual(url("\U0001F3F3\uFE0F\u200D\U0001F308"), base + "1f3f3-fe0f-200d-1f308.png")

    def test_emoji_frames_fall_back_to_twemoji(self):
        from PIL import Image
        seq = "\U0001F600"
        path = self.em.image_path(self.dir, self.em.twemoji_url(seq))
        path.parent.mkdir(parents=True)
        Image.new("RGBA", (72, 72), (250, 200, 0, 255)).save(path, "PNG")
        got = self.em.emoji_frames(seq, 28, self.dir, None)
        self.assertEqual([(f.size, f.getpixel((5, 5))) for f, _ in got], [((28, 28), (250, 200, 0, 255))])
        self.assertEqual(self.em.emoji_frames(seq, 28, self.dir, self.em.emoji_font())[0][0].height, 28)
        if swarmlib.MACOS:
            plain = "/System/Library/Fonts/Helvetica.ttc"
        elif swarmlib.WINDOWS:
            plain = "C:/Windows/Fonts/arial.ttf"
        else:
            plain = subprocess.run(["fc-match", "-f", "%{file}", "sans"], capture_output=True,
                                   text=True, timeout=5).stdout
        with self.assertRaises(ValueError):
            self.em.render_emoji(seq, 28, plain)
        got = self.em.emoji_frames(seq, 28, self.dir, plain)
        self.assertEqual(got[0][0].getpixel((5, 5)), (250, 200, 0, 255), "a font without colour falls back")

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
        got = self.em.twitch_defaults()
        self.assertEqual(got["Kappa"], ["https://static-cdn.jtvnw.net/emoticons/v2/25/default/dark/2.0", False])
        self.assertIn("PogChamp", got)

    def fake_fetch(self, fail=()):
        calls = []
        bodies = {"bttv": BTTV, "ffz": FFZ, "7tv": SEVENTV, "twitch": TWITCH_GLOBALS}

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
        self.assertEqual(len(calls), 4)
        self.assertIn("catJAM", idx)
        self.assertIn("Kappa", idx)
        self.em.load_index(self.dir, fetch, now=1000.0 + 23 * 3600)
        self.assertEqual(len(calls), 4)
        self.em.load_index(self.dir, fetch, now=1000.0 + 25 * 3600)
        self.assertEqual(len(calls), 8)

    def test_twitch_refresh_and_offline_fallback(self):
        fetch, _ = self.fake_fetch()
        idx = self.em.load_index(self.dir, fetch, now=1000)
        self.assertEqual(idx["NewGlobal"], ["https://static-cdn.jtvnw.net/emoticons/v2/emotesv2_abc/default/dark/2.0", False])
        self.assertIn("/123/", idx["Kappa"][0])
        self.assertIn("PogChamp", idx)
        foreign = "https://invalid.example/emoticons/v2/25/default/light/1.0"
        for body in ([], None, [{"provider": 0, "code": "bad", "urls": [{"url": foreign}]}]):
            def stale(url):
                return json.dumps(body) if url == self.em.PROVIDERS["twitch"][0] else fetch(url)
            self.assertEqual(self.em.load_index(self.dir, stale, now=1000 + 25 * 3600), idx)
        self.assertEqual(self.em.load_index(self.dir, refresh=False), idx)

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
                               self.em.PROVIDERS["7tv"][0]: SEVENTV,
                               self.em.PROVIDERS["twitch"][0]: TWITCH_GLOBALS}[url]).encode()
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

    def test_frames_keep_native_size_when_scaled(self):
        from PIL import Image
        smiley = self.dir / "s.png"
        Image.new("RGBA", (48, 36), (9, 9, 9, 255)).save(smiley)
        self.assertEqual(self.em.frames(smiley, scale=0.5)[0][0].size, (24, 18))
        self.assertEqual(self.em.frames(smiley, scale=16 / 11 / 2)[0][0].size, (35, 26))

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

    def test_popular_channel_emotes_offline(self):
        codes = self.em.merged({"ts": 0, "providers": {}})
        for code in ("LULW", "POGGERS", "WeirdChamp", "pepeD", "COPIUM", "Clueless", "ICANT", "xdd", "HUH", "Kapp"):
            self.assertIn(code, codes)
            self.assertRegex(codes[code][0], r"^https://cdn\.(7tv\.app|frankerfacez\.com)/emote/")
            self.assertFalse(codes[code][1], f"{code} is not zero width")
        text = "LULW Susge WICKED modCheck catKISS Erm Copium"
        self.assertEqual([p for p, hit in self.em.tokenize(text, codes) if hit], text.split())

    def test_fit_keeps_every_frame(self):
        from PIL import Image
        gif = self.dir / "big.gif"
        imgs = [Image.new("RGB", (800, 600), c) for c in ((250, 0, 0), (0, 250, 0), (0, 0, 250))]
        imgs[0].save(gif, save_all=True, append_images=imgs[1:], duration=[50, 0, 300], loop=0)
        got = self.em.fit(gif, 420, 300)
        self.assertEqual([f[0].size for f in got], [(400, 300)] * 3)
        self.assertEqual([f[1] for f in got], [50, 100, 300])
        self.assertEqual([f[0].getpixel((200, 150))[:3] for f in got], [(250, 0, 0), (0, 250, 0), (0, 0, 250)])
        webp = self.dir / "small.webp"
        imgs = [Image.new("RGBA", (60, 40), c) for c in ((9, 9, 9, 255), (99, 99, 99, 255))]
        imgs[0].save(webp, save_all=True, append_images=imgs[1:], duration=[70, 80], loop=0, lossless=True)
        got = self.em.fit(webp, 420, 300)
        self.assertEqual([(f[0].size, f[1]) for f in got], [((60, 40), 70), ((60, 40), 80)], "never enlarged")
        still = self.em.fit(tiny_image(self.dir / "s.png", (1, 2, 3), size=500), 420, 300)
        self.assertEqual([(f[0].size, f[1]) for f in still], [((300, 300), 100)])

    def test_fit_size_caps_both_sides_never_enlarges(self):
        self.assertEqual(self.em.fit_size(900, 600, 800, 800), (800, 533))
        self.assertEqual(self.em.fit_size(1000, 3000, 800, 700), (233, 700))
        self.assertEqual(self.em.fit_size(300, 200, 800, 800), (300, 200))
        self.assertEqual(self.em.fit_size(5000, 4, 800, 800), (800, 1))

    def test_fit_first_frame_only(self):
        from PIL import Image
        gif = self.dir / "big.gif"
        imgs = [Image.new("RGB", (900, 600), c) for c in ((250, 0, 0), (0, 250, 0))]
        imgs[0].save(gif, save_all=True, append_images=imgs[1:], duration=[50, 60], loop=0)
        got = self.em.fit(gif, 800, 800, count=1)
        self.assertEqual([(f[0].size, f[0].getpixel((5, 5))[:3]) for f in got], [((800, 533), (250, 0, 0))])

    def test_matches_prefix_then_substring(self):
        codes = dict.fromkeys(["Kappa", "KappaPride", "kappaRoss", "Kappu", "PogChamp", "Clap", "catJAM", "CATS",
                               "EZ", "LUL", "OMEGALUL", "KEKLUL", ":)"])
        self.assertEqual(self.em.matches("kap", codes), ["Kappa", "KappaPride", "kappaRoss", "Kappu"])
        self.assertEqual(self.em.matches("KAPPAP", codes), ["KappaPride"])
        self.assertEqual(self.em.matches("ca", codes), ["catJAM", "CATS"])
        self.assertEqual(self.em.matches("lul", codes, inner=True), ["LUL", "KEKLUL", "OMEGALUL"])
        self.assertEqual(self.em.matches("am", codes, inner=True), ["catJAM", "PogChamp"])
        self.assertEqual(self.em.matches("a", codes, inner=True, cap=3), ["catJAM", "CATS", "Clap"])
        self.assertEqual(self.em.matches("e", codes, inner=True), ["EZ", "KappaPride", "KEKLUL", "OMEGALUL"])
        self.assertEqual(self.em.matches("", codes), [])
        self.assertEqual(self.em.matches("zzz", codes, inner=True), [])


class TestNameFont(unittest.TestCase):
    def test_named_face_and_fontconfig_alias(self):
        import chat
        for family in ("Segoe UI Semibold", "Segoe UI"):
            with self.subTest(family=family), unittest.mock.patch.object(chat, "FAMILY", "Segoe UI"), \
                    unittest.mock.patch.object(chat.tkfont, "Font") as make:
                make.return_value.actual.return_value = {"family": family, "weight": "bold"}
                chat.name_font(16)
                make.assert_called_once_with(family="Segoe UI Semibold", size=16)

    def test_missing_face_rejects_silent_substitution(self):
        import chat
        with unittest.mock.patch.object(chat.tkfont, "Font") as make:
            make.return_value.actual.return_value = {"family": "Noto Sans", "weight": "normal"}
            chat.name_font(18)
            make.assert_called_with(family=chat.FAMILY, size=18, weight="bold")


class TestClock(unittest.TestCase):
    def test_twelve_hour_without_padding(self):
        import chat
        at = lambda h, m: time.mktime((2026, 12, 12, h, m, 0, 0, 0, -1))
        self.assertEqual([chat.clock(at(h, m)) for h, m in ((0, 7), (9, 30), (12, 0), (13, 5), (23, 59))],
                         ["12:07 ", "9:30 ", "12:00 ", "1:05 ", "11:59 "])


class Low:
    # an rng that always picks the low end, so delays are exact
    def uniform(self, a, _b):
        return a


class TestDelay(unittest.TestCase):
    def test_timer_override_requires_positive_milliseconds(self):
        import chat
        for raw, expected in (("30", 30), ("0", 300), ("-1", 300), ("bad", 300), ("", 300)):
            with self.subTest(raw=raw), unittest.mock.patch.dict(os.environ, SWARM_POLL_MS=raw):
                self.assertEqual(chat._env_ms("SWARM_POLL_MS"), expected)

    def test_paint_waits_for_badges_to_settle(self):
        import chat
        view = unittest.mock.Mock(history=[])
        badge = ("badge:test",)
        view.emotes = types.SimpleNamespace(urls={badge: "test"}, frames={}, failed=set())
        with unittest.mock.patch.dict(os.environ, SWARM_TEST_PAINT="1"), unittest.mock.patch.object(chat, "log") as log:
            chat.Chat.painted(view)
            log.assert_not_called()
            view.emotes.frames[badge] = object()
            chat.Chat.painted(view)
            view.tk.update_idletasks.assert_called_once()
            log.assert_called_once_with("painted messages=0")
            view.emotes.frames.clear()
            view.emotes.failed.add(badge)
            chat.Chat.painted(view)
            self.assertEqual(log.call_count, 2)

    def setUp(self):
        import chat
        self.show_at = chat.show_at

    def burst(self, lines, rng):
        # chained the way the window chains it, each show time feeds the next call
        out, last = [], 0.0
        for at, length in lines:
            last = self.show_at(at, length, last, rng, 0.3, 2.0)
            out.append(last)
        return out

    def test_delay_grows_with_length_inside_bounds(self):
        times = [self.show_at(0, n, 0.0, Low(), 0.3, 2.0) for n in (0, 200, 400, 5000)]
        self.assertEqual([round(t, 3) for t in times], [0.3, 0.725, 1.15, 2.0])

    def test_burst_is_staggered_in_order_within_bounds(self):
        import random
        lines = [(0, 40), (0.01, 300), (0.02, 5), (0.03, 120)]
        for seed in range(50):
            got = self.burst(lines, random.Random(seed))
            self.assertEqual(got, sorted(got), f"seed {seed} keeps order")
            for (at, _), t in zip(lines, got):
                self.assertTrue(at + 0.3 <= t <= at + 2.0, f"seed {seed} delay {t - at:.3f}")
        self.assertEqual([round(t, 3) for t in self.burst([(0, 0)] * 3, Low())], [0.3, 0.45, 0.6],
                         "a burst never lands at once")
        self.assertEqual([round(t, 3) for t in self.burst([(0, 400)] * 8, Low())],
                         [1.15, 1.3, 1.45, 1.6, 1.75, 1.9, 2.0, 2.0], "a long burst stops at the cap")

    def test_later_line_waits_for_the_last_shown(self):
        self.assertEqual(round(self.show_at(1.0, 0, 1.2, Low(), 0.3, 2.0), 3), 1.35)


class TestWaitReady(unittest.TestCase):
    def test_ready_line_split_across_writes_still_counts(self):
        import importlib.machinery
        import importlib.util
        import threading
        loader = importlib.machinery.SourceFileLoader("swarm_cli", SWARM)
        cli = importlib.util.module_from_spec(importlib.util.spec_from_loader("swarm_cli", loader))
        loader.exec_module(cli)
        d = tempfile.mkdtemp(prefix="swarm-ready-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        log = Path(d, "window.log")
        log.write_bytes(b"[chat] start\n[chat] rea")

        def finish():
            time.sleep(0.5)
            with log.open("ab") as f:
                f.write(b"dy messages=0\n")
        threading.Thread(target=finish).start()
        proc = type("P", (), {"poll": lambda self: None, "pid": 0})()
        cli.wait_ready(proc, log, 0)


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="swarm-cfg-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = Path(self.dir, "sub", "settings.json")

    def test_missing_file_gives_defaults(self):
        import settings
        self.assertEqual(settings.load(self.path), settings.DEFAULTS)

    def test_save_then_load_round_trips_changes(self):
        import settings
        settings.save(self.path, dict(settings.DEFAULTS, image_hover=False, image_hover_max=500))
        got = settings.load(self.path)
        self.assertEqual((got["image_hover"], got["image_hover_max"]), (False, 500))

    def test_unknown_keys_and_wrong_types_fall_back(self):
        import settings
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"bogus": 1, "image_hover": "yes", "image_hover_max": 640}))
        got = settings.load(self.path)
        self.assertNotIn("bogus", got)
        self.assertEqual((got["image_hover"], got["image_hover_max"]), (True, 640))

    def test_bool_is_not_an_int_but_an_int_is_a_float(self):
        import settings
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"image_hover_max": True, "temperature": 1}))
        got = settings.load(self.path)
        self.assertEqual((got["image_hover_max"], got["temperature"]), (800, 1.0))
        self.assertIs(type(got["temperature"]), float)

    def test_numbers_are_clamped_to_their_limits(self):
        import settings
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"emote_every": 0, "temperature": 3.5, "image_hover_max": 5}))
        got = settings.load(self.path)
        self.assertEqual((got["emote_every"], got["temperature"], got["image_hover_max"]), (1, 1.0, 64))
        self.assertEqual(settings.coerce("banter_every", "-4"), 1)

    def test_broken_file_gives_defaults(self):
        import settings
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{nope")
        with self.assertLogs("swarm.cfg") as logs:
            self.assertEqual(settings.load(self.path), settings.DEFAULTS)
        self.assertIn(str(self.path), logs.output[0])
        self.assertIn("JSONDecodeError", logs.output[0])

    def test_non_object_file_is_logged(self):
        import settings
        self.path.parent.mkdir(parents=True)
        self.path.write_text("[1, 2]")
        with self.assertLogs("swarm.cfg") as logs:
            self.assertEqual(settings.load(self.path), settings.DEFAULTS)
        self.assertIn("not an object", logs.output[0])

    def test_stall_minutes_lives_on_agents_with_default_five(self):
        import settings
        self.assertEqual(settings.SPEC["stall_minutes"][:2], (5, "Agents"))
        self.assertIn("stall_minutes", settings.pages()["Agents"])
        for raw, want in ((0, 1), (12, 12), (90, 60), ("7", 5)):
            self.assertEqual(settings.valid("stall_minutes", raw), want, raw)

    def test_path_follows_env(self):
        import settings
        with unittest.mock.patch.dict(os.environ, SWARM_CONFIG=str(self.path)):
            self.assertEqual(settings.path(), self.path)

    def extra_rows(self):
        import settings
        rows = {"zz_ratio": (0.5, "Zebra", "A ratio"), "zz_name": ("x", "Zebra", "A name")}
        settings.SPEC.update(rows)
        settings.DEFAULTS.update({k: v[0] for k, v in rows.items()})
        self.addCleanup(lambda: [(settings.SPEC.pop(k), settings.DEFAULTS.pop(k)) for k in rows])

    def test_pages_come_from_spec(self):
        import settings
        self.extra_rows()
        got = settings.pages()
        self.assertEqual(list(got)[:4], ["Images", "Mentions", "Emotes", "Code"])
        self.assertEqual(got["Mentions"][:2], ["mention_hover", "at_popup"])
        self.assertEqual(got["Emotes"], ["emote_popup", "emoji_images"])
        self.assertIs(settings.DEFAULTS["emoji_images"], True)
        self.assertEqual(got["Zebra"], ["zz_ratio", "zz_name"])
        self.assertEqual(sorted(k for keys in got.values() for k in keys), sorted(settings.SPEC))

    def test_control_text_round_trips(self):
        import settings
        self.extra_rows()
        for key, value in settings.DEFAULTS.items():
            raw = value if type(value) is bool else str(value)
            self.assertEqual(settings.coerce(key, raw), value, key)
        self.assertEqual(settings.coerce("image_hover_max", " 640 "), 640)
        self.assertEqual(settings.coerce("zz_ratio", "0.25"), 0.25)
        self.assertEqual(settings.coerce("zz_name", "two words"), "two words")
        for bad in ("", "abc", "2.5"):
            self.assertIsNone(settings.coerce("image_hover_max", bad), bad)
        self.assertIsNone(settings.coerce("zz_ratio", "half"))

    def test_boss_name_is_a_short_word_on_the_you_page(self):
        import settings
        self.assertEqual(settings.DEFAULTS["boss_name"], "THE_BOSS")
        self.assertIn("boss_name", settings.pages()["You"])
        for good in ("Chief", "a", "x_9", "A" * 25):
            self.assertEqual(settings.valid("boss_name", good), good)
        for bad in ("", "A" * 26, "two words", "a-b", "@chief", "ch\u00efef", "chief\n", 7, "swarm", "Manager"):
            self.assertEqual(settings.valid("boss_name", bad), "THE_BOSS", bad)
        self.assertEqual(settings.coerce("boss_name", "no good"), "THE_BOSS")

    def test_choice_keeps_only_listed_values(self):
        import settings
        settings.SPEC["zz_size"] = ("small", "Zebra", "A size")
        settings.DEFAULTS["zz_size"] = "small"
        settings.CHOICES["zz_size"] = ("small", "large")
        self.addCleanup(lambda: [d.pop("zz_size") for d in (settings.SPEC, settings.DEFAULTS, settings.CHOICES)])
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"zz_size": "large"}))
        self.assertEqual(settings.load(self.path)["zz_size"], "large")
        for bad in ("huge", "Large", " large", 3):
            self.assertEqual(settings.valid("zz_size", bad), "small", bad)
        self.assertEqual(settings.coerce("zz_size", "large"), "large")
        self.assertEqual(settings.coerce("zz_size", "huge"), "small")
        self.assertTrue(all(settings.DEFAULTS[k] in v for k, v in settings.CHOICES.items() if k != "zz_size"))


class TestAtHits(unittest.TestCase):
    # agents come most recent speaker first
    def test_bare_at_lists_every_agent_by_recency(self):
        import chat
        self.assertEqual(chat.at_hits("", ["otter", "bob", "Ada"]), ["@otter", "@bob", "@Ada"])

    def test_prefix_beats_a_more_recent_substring(self):
        import chat
        self.assertEqual(chat.at_hits("o", ["scout", "bob", "otter"]), ["@otter", "@scout", "@bob"])
        self.assertEqual(chat.at_hits("O", ["scout", "oak", "otter"]), ["@oak", "@otter", "@scout"])

    def test_letters_filter_prefix_then_substring(self):
        import chat
        recent = ["rob", "bob", "otter", "bix", "ada"]
        self.assertEqual(chat.at_hits("b", recent), ["@bob", "@bix", "@rob"])
        self.assertEqual(chat.at_hits("BO", recent), ["@bob"])
        self.assertEqual(chat.at_hits("t", recent), ["@otter"])
        self.assertEqual(chat.at_hits("zz", recent), [])

    def test_capped(self):
        import chat
        self.assertEqual(len(chat.at_hits("", [f"a{i}" for i in range(50)])), chat.POP_CAP)


class TestSpin(unittest.TestCase):
    def test_spinboxes_follow_limits(self):
        import chat
        self.assertEqual(chat.spin("temperature"), {"from_": 0.0, "to": 1.0, "increment": 0.1})
        self.assertEqual(chat.spin("emote_every"), {"from_": 1, "to": 20, "increment": 1})
        self.assertEqual(chat.spin("max_subagents"), {"from_": 1, "to": 8, "increment": 1})


class TestReloadOrder(unittest.TestCase):
    def test_each_source_comes_after_the_sources_it_imports(self):
        import chat
        files = list(chat.sources())
        late = []
        for i, f in enumerate(files):
            later = {g.stem for g in files[i + 1:]}
            for node in ast.walk(ast.parse(f.read_text())):
                if isinstance(node, ast.Import):
                    late += [(f.stem, a.name) for a in node.names if a.name in later]
                elif isinstance(node, ast.ImportFrom) and node.module in later:
                    late.append((f.stem, node.module))
        self.assertEqual(late, [], "module imports one reloaded after it")


CHOICE_DIALOG = """\
import json, re, sys, tkinter as tk, types
import chat, settings
settings.SPEC["zz_size"] = ("small", "Zebra", "A size")
settings.DEFAULTS["zz_size"] = "small"
settings.CHOICES["zz_size"] = ("small", "large", "huge")
root = tk.Tk()
dialog = chat.Options(types.SimpleNamespace(tk=root, pin=tk.BooleanVar(), cfg=settings.load(),
                                           emotes=types.SimpleNamespace(badge=lambda name: None), size=11))
row = [w for w in dialog.frames["Zebra"].winfo_children() if isinstance(w, tk.Frame)][-1]
box = [w for w in row.winfo_children() if w.winfo_class() == "Menubutton"][0]
menu = root.nametowidget(box["menu"])
picks = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)]
menu.invoke(picks.index("large"))
dialog.apply()
look = {k: str(box.cget(k)) for k in ("text", "bg", "relief")}
print(json.dumps({"picks": picks, "menu_bg": str(menu["bg"]), **look,
                  "saved": json.loads(settings.path().read_text())["zz_size"]}))
"""


class TestChoiceDialog(unittest.TestCase):
    def test_choice_setting_is_a_dropdown(self):
        root = tempfile.mkdtemp(prefix="swarm-choice-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with gui_display() as display:
            r = subprocess.run([sys.executable, "-c", CHOICE_DIALOG], capture_output=True, text=True, timeout=30,
                               cwd=HERE, env=gui_env(root, display))
        self.assertEqual(r.returncode, 0, r.stderr)
        import chat
        got = json.loads(r.stdout.splitlines()[-1])
        self.assertEqual(got["picks"], ["small", "large", "huge"])
        self.assertEqual((got["text"], got["saved"]), ("large", "large"))
        self.assertEqual((got["bg"], got["menu_bg"], got["relief"]), (chat.INPUT, chat.INPUT, "flat"))


IMAGE_COMPOSER = """\
import argparse, json, sys, time
from pathlib import Path
from PIL import Image
import chat
d = Path(sys.argv[1])
d.mkdir()
(d / "chat.jsonl").touch()
c = chat.Chat(argparse.Namespace(dir=str(d), room="g", font_size=16, geometry=None, pin=False, max_hours=0.01, poll_ms=300))
c.tk.update()
c.entry.focus_force()
c.tk.update()
source = d.parent / "picked.png"
Image.new("RGB", (711, 402), "red").save(source)
asked = []
reply = [str(source)]
def fake_ask(**kw):
    asked.append(kw)
    return reply[0]
chat.pick_file = lambda key, parent: None
chat.filedialog.askopenfilename = fake_ask
c.entry.insert("end", "check this")
upload = next(w for w in c.box.master.winfo_children()
              if w.winfo_class() == "Button" and w["text"] == "Upload Image")
def press(next_reply):
    reply[0] = next_reply
    n, end = len(asked), time.monotonic() + 20
    upload.invoke()
    while len(asked) == n and time.monotonic() < end:
        c.tk.update()
        time.sleep(0.05)
press(str(source))
press("")
source.unlink()
c.entry.event_generate("<Return>")
paste = sys.argv[2]
if paste == "<<Paste>>":
    chat.clipboard_image = lambda root: d.parent / "screenshot.png"
c.entry.event_generate(paste)
c.tk.update_idletasks()
assert c.attachment.winfo_ismapped() and c.attachment["image"], "missing preview"
c.attachment.invoke()
c.tk.update_idletasks()
assert not c.attachment.winfo_ismapped(), "preview still visible"
c.entry.event_generate("<Return>")
c.entry.event_generate(paste)
before = len(chat.lib.read_new("g", "early"))
c.entry.event_generate("<Return>")
c.entry.insert("end", "next")
c.entry.event_generate("<Return>")
print(json.dumps([before, chat.lib.read_new("g", "reviewer")]))
c.tk.destroy()
"""


def seed_image_clipboard(path):
    if swarmlib.MACOS:
        script = """on run argv
            set the clipboard to (read (POSIX file (item 1 of argv)) as «class PNGf»)
        end run"""
        subprocess.run(["osascript", "-", str(path)], input=script, text=True, check=True, timeout=15)
        return "<Command-v>"
    if swarmlib.WINDOWS:
        script = """
            $ErrorActionPreference = 'Stop'
            Add-Type -AssemblyName System.Windows.Forms
            $image = [System.Drawing.Image]::FromFile($env:SWARM_PNG)
            try { [System.Windows.Forms.Clipboard]::SetImage($image) } finally { $image.Dispose() }
        """
        subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-Command", script],
                       env=dict(os.environ, SWARM_PNG=str(path)), check=True, timeout=15)
        return "<Control-v>"
    raise RuntimeError("Native clipboard probe requires macOS or Windows")


class TestImageComposer(unittest.TestCase):
    @unittest.skipIf(swarmlib.WINDOWS or swarmlib.MACOS, "Tk on X11")
    def test_paste_tk_hex_png_across_chunks(self):
        import chat
        from PIL import Image
        original = Image.frombytes("L", (256, 256), bytes(range(256)) * 256)
        data = io.BytesIO()
        original.save(data, "PNG", compress_level=0)
        formats = {"TARGETS": "UTF8_STRING image/png", "image/png": " ".join(map(hex, data.getvalue()))}
        root = types.SimpleNamespace(clipboard_get=lambda type: formats[type])
        with chat.clipboard_image(root) as pasted:
            self.assertEqual(pasted.size, original.size)
            self.assertEqual(pasted.tobytes(), original.tobytes())

    def test_picker_and_paste_send_only_on_enter(self):
        from PIL import Image
        with tempfile.TemporaryDirectory(prefix="swarm-input-") as root, gui_display() as display:
            room = Path(root, "g")
            screenshot = Image.new("RGB", (729, 413), "blue")
            screenshot.paste("orange", (3, 9, 210, 130))
            fixture = Path(root, "screenshot.png")
            screenshot.save(fixture)
            paste = "<<Paste>>"
            if os.environ.get("SWARM_TEST_NATIVE_CLIPBOARD") == "1":
                paste = seed_image_clipboard(fixture)
                fixture.unlink()
                print(f"[clipboard] testing {paste}", flush=True)
            r = subprocess.run([sys.executable, "-c", IMAGE_COMPOSER, str(room), paste], capture_output=True,
                               text=True, timeout=30, cwd=HERE, env=gui_env(root, display))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            before, messages = json.loads(r.stdout.splitlines()[-1])
            self.assertEqual(before, 1)
            self.assertEqual([(m["from"], m["type"], m["text"]) for m in messages],
                             [("boss", "image", "check this"), ("boss", "image", ""), ("boss", "msg", "next")])
            for m, expected in zip(messages, [Image.new("RGB", (711, 402), "red"), screenshot]):
                path = Path(m["image"])
                self.assertIn(room, path.parents)
                with Image.open(path) as image:
                    self.assertEqual(image.size, expected.size)
                    self.assertTrue(image.convert("RGB").tobytes() == expected.tobytes(), path)


NAMED_BOSS_WINDOW = """\
import argparse, json, os, sys, time
import chat
d = sys.argv[1]
os.makedirs(d, exist_ok=True)
open(os.path.join(d, "chat.jsonl"), "w").close()
c = chat.Chat(argparse.Namespace(dir=d, room="g", font_size=16, geometry=None, pin=False, max_hours=0.01, poll_ms=300))
for i, (who, text, to) in enumerate((("ada", "done @chief_9", None), ("cog", "hi", "boss"), ("boss", "ship it", None),
                                     ("bix", "plain", None), ("dee", "old name @THE_BOSS", None))):
    c.display({"ts": time.time(), "from": who, "text": text, "to": to})
c.tk.update()
t = c.text
spots = []
for word in ("@Chief_9", "@THE_BOSS"):
    at = t.search(word, "1.0", "end")
    spots.append([n for n in t.tag_names(at) if not n.startswith(("own", "row", "mention"))] if at else None)
rows = [t.tag_names(f"{n}.0") for n in range(1, 6)]
print(json.dumps({"hint": c.hint["text"], "agents": list(c.agents), "spots": spots, "gold": t.tag_cget("n:boss", "foreground"),
                  "rows": [next(n for n in r if n.startswith(("own", "row", "mention")))[:-1] for r in rows]}))
c.tk.destroy()
"""


class TestNamedBossWindow(unittest.TestCase):
    def test_window_uses_the_boss_name(self):
        root = tempfile.mkdtemp(prefix="swarm-named-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with gui_display() as display:
            env = gui_env(root, display)
            Path(env["SWARM_CONFIG"]).write_text(json.dumps({"boss_name": "Chief_9", "chat_delay": False}))
            r = subprocess.run([sys.executable, "-c", NAMED_BOSS_WINDOW, str(Path(root, "g"))], capture_output=True,
                               text=True, timeout=30, cwd=HERE, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout.splitlines()[-1])
        self.assertEqual(got["hint"], "Send message as Chief_9...")
        self.assertIn("[chat] shown Chief_9: ship it", r.stderr)
        self.assertIn("[chat] shown cog: @Chief_9 hi", r.stderr)
        self.assertIn("[chat] shown dee: old name @Chief_9", r.stderr)
        self.assertEqual(got["spots"], [["at", "n:boss"], None], "the name is a boss mention, the alias is rewritten")
        self.assertEqual(got["gold"], "#ffd75f")
        self.assertEqual(got["rows"], ["mention", "mention", "own", "row", "mention"])
        self.assertEqual(got["agents"], ["ada", "cog", "bix", "dee"], "the boss stays out of the agent list")


BADGE_DIALOG = """\
import json, tkinter as tk, types
import chat, settings
root = tk.Tk()
made = {}
def badge(name):
    # a failed badge comes back as None, like the real cache
    if name == "glitchcon":
        return None
    made[name] = made.get(name) or tk.PhotoImage(width=4, height=4)
    return made[name]
fake = types.SimpleNamespace(tk=root, pin=tk.BooleanVar(), cfg=settings.load(), emotes=types.SimpleNamespace(badge=badge),
                             size=22)
dialog = chat.Options(fake)
out = {}
for key in ("boss_badge", "boss_clanker"):
    row = [w for w in dialog.frames["You"].winfo_children() if isinstance(w, tk.Frame)][list(settings.pages()["You"]).index(key)]
    box = [w for w in row.winfo_children() if w.winfo_class() == "Menubutton"][0]
    menu = root.nametowidget(box["menu"])
    names = {str(p): n for n, p in made.items()}
    # rows without a badge get a spacer as wide as one, reported by its width
    look = lambda img: names.get(str(img)) or f"blank{root.tk.call('image', 'width', img)}"
    entries = {menu.entrycget(i, "label"): look(menu.entrycget(i, "image")) for i in range(menu.index("end") + 1)}
    before = names.get(str(box.cget("image")))
    menu.invoke(list(entries).index(settings.CHOICES[key][2]))
    out[key] = {"entries": entries, "before": before, "after": names.get(str(box.cget("image")))}
print(json.dumps(out))
"""


BROWSE_DIALOG = """\
import json, sys, time, tkinter as tk, types
from tkinter import filedialog
import chat, settings
root = tk.Tk()
asked = []
def ask(**kw):
    asked.append(kw)
    return sys.argv[1] if len(asked) == 1 else ""
filedialog.askopenfilename = ask
fake = types.SimpleNamespace(tk=root, pin=tk.BooleanVar(), cfg=settings.load(),
                             emotes=types.SimpleNamespace(badge=lambda name: None), size=11)
dialog = chat.Options(fake)
row = [w for w in dialog.frames["You"].winfo_children() if isinstance(w, tk.Frame)][
    list(settings.pages()["You"]).index("boss_clanker_image")]
button = [w for w in row.winfo_children() if w.winfo_class() == "Button"][0]
def press():
    # without a portal the pick falls back to tk on a later tick
    n, end = len(asked), time.monotonic() + 20
    button.invoke()
    while len(asked) == n and time.monotonic() < end:
        root.update()
        time.sleep(0.05)
press()
picked = dialog.vars["boss_clanker_image"].get()
press()
kept = dialog.vars["boss_clanker_image"].get()
dialog.apply()
print(json.dumps({"label": button.cget("text"), "picked": picked, "kept": kept,
                  "types": [list(t) for t in asked[0]["filetypes"]], "parent": str(asked[0]["parent"]) == str(dialog.win),
                  "saved": json.loads(settings.path().read_text())["boss_clanker_image"]}))
"""


PORTAL_PARENT = """\
import json, subprocess, sys, time, tkinter as tk
from pathlib import Path
import chat
# the window manager sees the window that carries the title, not tk's inner window
TOPLEVEL = lambda title: "x11:%x" % int(subprocess.run(["xdotool", "search", "--name", f"^{title}$"],
                                                       capture_output=True, text=True, timeout=10).stdout.split()[0])
root = tk.Tk()
root.title("swarm parent probe")
root.update()
window = chat.Chat.__new__(chat.Chat)
window.tk = root
png, notes, opened = map(Path, sys.argv[1:])
parent = chat.window_id(root)
# one at a time, each waits for the app it launches
for n, go in enumerate((lambda: window.open(str(png), parent=parent), lambda: window.open(str(notes), parent=parent),
                        lambda: window.reveal(png, parent)), 1):
    go()
    end = time.monotonic() + 15
    while time.monotonic() < end and not (opened.exists() and len(opened.read_text().splitlines()) >= n):
        time.sleep(0.1)
time.sleep(0.5)
print(json.dumps({"parent": parent, "toplevel": TOPLEVEL("swarm parent probe")}))
"""


PORTAL_BROWSE = """\
import json, subprocess, sys, time, tkinter as tk, types
from tkinter import filedialog
import chat, settings
# the window manager sees the window that carries the title, not tk's inner window
TOPLEVEL = lambda title: "x11:%x" % int(subprocess.run(["xdotool", "search", "--name", f"^{title}$"],
                                                       capture_output=True, text=True, timeout=10).stdout.split()[0])
root = tk.Tk()
asked = []
def ask(**kw):
    asked.append([list(t) for t in kw["filetypes"]])
    return "/from/tk.png"
filedialog.askopenfilename = ask
logs, log = [], chat.log
chat.log = lambda msg: logs.append(msg) or log(msg)
fake = types.SimpleNamespace(tk=root, pin=tk.BooleanVar(), cfg=settings.load(),
                             emotes=types.SimpleNamespace(badge=lambda name: None), size=11)
dialog = chat.Options(fake)
dialog.vars["boss_clanker_image"].set(sys.argv[1])
row = [w for w in dialog.frames["You"].winfo_children() if isinstance(w, tk.Frame)][
    list(settings.pages()["You"]).index("boss_clanker_image")]
button = [w for w in row.winfo_children() if w.winfo_class() == "Button"][0]
button.invoke()
end = time.monotonic() + 50
while time.monotonic() < end and not (asked or any(m.startswith("browse kind=portal") for m in logs)):
    root.update()
    time.sleep(0.05)
# the answer reaches tk on a later tick
for _ in range(10):
    root.update()
    time.sleep(0.05)
print(json.dumps({"path": dialog.vars["boss_clanker_image"].get(), "tk": asked,
                  "toplevel": TOPLEVEL("swarm options")}))
"""


PORTAL_UPLOAD = """\
import argparse, json, re, subprocess, sys, time
from pathlib import Path
from tkinter import filedialog
import chat
TOPLEVEL = lambda title: "x11:%x" % int(subprocess.run(["xdotool", "search", "--name", f"^{re.escape(title)}$"],
                                                       capture_output=True, text=True, timeout=10).stdout.split()[0])
d = Path(sys.argv[1]) / "room"
d.mkdir(exist_ok=True)
(d / "chat.jsonl").touch()
asked = []
filedialog.askopenfilename = lambda **kw: asked.append(kw) or ""
logs, log = [], chat.log
chat.log = lambda msg: logs.append(msg) or log(msg)
c = chat.Chat(argparse.Namespace(dir=str(d), room="g", font_size=16, geometry=None, pin=False, max_hours=0.01, poll_ms=300))
c.tk.update()
upload = next(w for w in c.box.master.winfo_children()
              if w.winfo_class() == "Button" and w["text"] == "Upload Image")
upload.invoke()
end = time.monotonic() + 30
while time.monotonic() < end and not (asked or any(m.startswith("browse kind=portal") for m in logs)):
    c.tk.update()
    time.sleep(0.05)
for _ in range(10):
    c.tk.update()
    time.sleep(0.05)
print(json.dumps({"attached": c.pending_image.size if c.pending_image else None, "tk": asked,
                  "toplevel": TOPLEVEL(c.tk.title())}))
c.tk.destroy()
"""


class TestBrowseOwnBadge(unittest.TestCase):
    def test_browse_fills_the_own_badge_path(self):
        root = tempfile.mkdtemp(prefix="swarm-browse-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        own = str(Path(root, "me.png"))
        with gui_display() as display:
            # no session bus, so no portal answers
            env = gui_env(root, display) | {"DBUS_SESSION_BUS_ADDRESS": f"unix:path={root}/no-bus"}
            r = subprocess.run([sys.executable, "-c", BROWSE_DIALOG, own], capture_output=True, text=True, timeout=60,
                               cwd=HERE, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout.splitlines()[-1])
        self.assertEqual(got["label"], "Browse...")
        # a cancelled pick keeps the path already there
        self.assertEqual((got["picked"], got["kept"], got["saved"]), (own, own, own))
        self.assertEqual(got["types"][0], ["PNG images", "*.png"])
        self.assertTrue(got["parent"])


class TestBadgeChoiceDialog(unittest.TestCase):
    def test_badge_choices_show_their_badge(self):
        import emotes
        import settings
        root = tempfile.mkdtemp(prefix="swarm-badge-choice-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with gui_display() as display:
            r = subprocess.run([sys.executable, "-c", BADGE_DIALOG], capture_output=True, text=True, timeout=30,
                               cwd=HERE, env=gui_env(root, display))
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout.splitlines()[-1])
        jobs = {b: "blank36" if b in ("none", "glitchcon") else b for b in settings.CHOICES["boss_badge"]}
        bots = {v: "blank36" if v == "none" else f"clanker-{v}" for v in settings.CHOICES["boss_clanker"]}
        self.assertEqual(got["boss_badge"]["entries"], jobs)
        self.assertEqual(got["boss_clanker"]["entries"], bots)
        self.assertEqual([got[k]["before"] for k in ("boss_badge", "boss_clanker")], ["broadcaster", None])
        self.assertEqual([got[k]["after"] for k in ("boss_badge", "boss_clanker")],
                         [list(emotes.BADGES)[1], "clanker-" + emotes.CLANKERS[1]])


OPTIONS_LAYOUT = """\
import json, re, sys, tkinter as tk, types
import chat, settings
# labels far wider than the screen still have to wrap inside it
for key, default in (("zz_note", ""), ("zz_flag", True)):
    settings.SPEC[key] = (default, "Zebra", "a label that goes on and on " * 12)
    settings.DEFAULTS[key] = default
size = int(sys.argv[1])
root = tk.Tk()
side = round(18 * size / chat.BASE_PT)
badges = {}
badge = lambda name: badges.setdefault(name, tk.PhotoImage(width=side, height=side))
fake = types.SimpleNamespace(tk=root, pin=tk.BooleanVar(), cfg=settings.load(), emotes=types.SimpleNamespace(badge=badge),
                             size=size)
dialog = chat.Options(fake)
win = dialog.win
CONTROLS = ("Entry", "Spinbox", "Menubutton", "Button")
box = lambda w: [w.winfo_rootx() - win.winfo_rootx(), w.winfo_rooty() - win.winfo_rooty(), w.winfo_width(),
                 w.winfo_height()]
out = {"pages": {}}
for page, keys in settings.pages().items():
    dialog.show(page)
    for _ in range(3):
        root.update()
    f = dialog.frames[page]
    widgets = [w for w in f.winfo_children() if w.winfo_class() != "Frame"]
    widgets += [c for r in f.winfo_children() if r.winfo_class() == "Frame" for c in r.winfo_children()]
    rows = [r for r in f.winfo_children() if r.winfo_class() == "Frame"]
    labels = [w for w in f.winfo_children() if w.winfo_class() == "Label"][1:]
    out["pages"][page] = {
        "win": [win.winfo_width(), win.winfo_height(), win.winfo_reqwidth(), win.winfo_reqheight()],
        "screen": [win.winfo_screenwidth(), win.winfo_screenheight()],
        "widgets": [{"class": w.winfo_class(), "text": str(w.cget("text")) if w.winfo_class() != "Entry" else "",
                     "box": box(w), "req": [w.winfo_reqwidth(), w.winfo_reqheight()]} for w in widgets],
        "columns": [box(r)[0::2] for r in rows], "label_x": [box(w)[0] for w in labels],
        "label_right": max([box(w)[0] + w.winfo_width() for w in labels], default=0),
        "control_x": min([box(r)[0] for r in rows], default=10 ** 6)}
    for key in keys:
        if key in chat.BADGE_CHOICES:
            mb = [w for w in widgets if w.winfo_class() == "Menubutton"][list(chat.BADGE_CHOICES).index(key)]
            need = max(dialog.font.measure(v) for v in settings.CHOICES[key]) + side
            out.setdefault("dropdowns", {})[key] = [mb.winfo_reqwidth(), mb.winfo_width(), need]
            out.setdefault("starts", {})[key] = [str(mb.cget("anchor")), mb.winfo_rootx(),
                                                 root.tk.call("image", "width", mb.cget("image"))]
print(json.dumps(out))
"""


class TestOptionsLayout(unittest.TestCase):
    def layout(self, size):
        root = tempfile.mkdtemp(prefix="swarm-options-layout-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with gui_display() as display:
            r = subprocess.run([sys.executable, "-c", OPTIONS_LAYOUT, str(size)], capture_output=True, text=True,
                               timeout=30, cwd=HERE, env=gui_env(root, display))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.splitlines()[-1])

    def check(self, size):
        got = self.layout(size)
        sizes = {tuple(p["win"][:2]) for p in got["pages"].values()}
        self.assertEqual(len(sizes), 1, f"one window size for every page {sizes}")
        for page, p in got["pages"].items():
            width, height, req_w, req_h = p["win"]
            self.assertEqual((width, height), (req_w, req_h), f"{page} window sized to its content")
            self.assertGreaterEqual((width, height), (320, 240), f"{page} window has a sane minimum")
            self.assertLessEqual(width, p["screen"][0], f"size={size} {page} window fits on the screen")
            self.assertLessEqual(height, p["screen"][1], f"size={size} {page} window fits on the screen")
            for w in p["widgets"]:
                x, y, ww, wh = w["box"]
                where = f"size={size} page={page} {w['class']} {w['text']!r} box={w['box']} req={w['req']} win={width}x{height}"
                self.assertGreaterEqual(min(x, y), 0, where)
                self.assertLessEqual(x + ww, width, where)
                self.assertLessEqual(y + wh, height, where)
                self.assertLessEqual(w["req"][0], ww, f"clipped {where}")
            self.assertLessEqual(len({tuple(c) for c in p["columns"]}), 1, f"{page} controls share one column {p['columns']}")
            self.assertLessEqual(len(set(p["label_x"])), 1, f"{page} labels share one column {p['label_x']}")
            self.assertLessEqual(p["label_right"], p["control_x"], f"{page} labels stay left of the controls")
        for key, (req, actual, need) in got["dropdowns"].items():
            self.assertGreaterEqual(min(req, actual), need, f"size={size} {key} fits its longest choice and badge")
        # badge and name start at one x in every badge row, whatever is picked
        starts = got["starts"]
        self.assertEqual({a for a, _, _ in starts.values()}, {"w"}, f"size={size} badge dropdowns anchor west {starts}")
        self.assertEqual(len({(x, w) for _, x, w in starts.values()}), 1, f"size={size} badges start in line {starts}")

    def test_every_row_fits_at_the_default_font(self):
        self.check(11)

    def test_every_row_fits_at_a_zoomed_font(self):
        self.check(28)


OPTIONS_PLACE = """\
import json, re, sys, tkinter as tk, types
import chat, settings
root = tk.Tk()
root.geometry(sys.argv[1])
root.update()
fake = types.SimpleNamespace(tk=root, pin=tk.BooleanVar(), cfg=settings.load(),
                             emotes=types.SimpleNamespace(badge=lambda name: None), size=11)
maps = []
root.bind_all("<Map>", lambda e: e.widget.winfo_toplevel() is e.widget is not root and
              maps.append([e.widget.winfo_rootx(), e.widget.winfo_rooty()]))
win = chat.Options(fake).win
for _ in range(3):
    root.update()
box = lambda w: [w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()]
# wm geometry places the frame, winfo root is the client area inside it
frame = lambda w: [a - int(b) for a, b in zip(box(w), re.findall(r"[+-](-?\\d+)", w.wm_geometry()))]
sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
probe = tk.Toplevel(root, width=win.winfo_width(), height=win.winfo_height())
probe.withdraw()
probe.transient(root)
probe.geometry(f"+{sw - win.winfo_width() // 2}+{sh - win.winfo_height() // 2}")
probe.deiconify()
for _ in range(3):
    root.update()
print(json.dumps({"chat": box(root), "dialog": box(win), "screen": [sw, sh], "maps": maps,
                  "frames": [frame(root), frame(win)], "probe": box(probe)}))
"""


class TestOptionsPlace(unittest.TestCase):
    def place(self, geometry):
        root = tempfile.mkdtemp(prefix="swarm-options-place-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        with gui_display() as display:
            r = subprocess.run([sys.executable, "-c", OPTIONS_PLACE, geometry], capture_output=True, text=True,
                               timeout=30, cwd=HERE, env=gui_env(root, display))
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout.splitlines()[-1])
        # a wm may place a window when it first maps and ignore a later move
        self.assertEqual(got["maps"][:1], [got["dialog"][:2]], f"first map lands where the dialog ends up {got}")
        return got

    def test_dialog_opens_centred_over_the_chat(self):
        got = self.place("600x500+250+200")
        (cx, cy, cw, ch), (dx, dy, dw, dh), frames = got["chat"], got["dialog"], got["frames"]
        # exact up to rounding unless the dialog frame differs from the chat frame
        tol = [1 + abs(a - b) for a, b in zip(*frames)]
        where = f"chat={cx},{cy} {cw}x{ch} dialog={dx},{dy} {dw}x{dh} frame offsets={frames}"
        self.assertLessEqual(abs((dx + dw / 2) - (cx + cw / 2)), tol[0], where)
        self.assertLessEqual(abs((dy + dh / 2) - (cy + ch / 2)), tol[1], where)

    def test_dialog_stays_on_screen_beside_an_edge(self):
        got = self.place("300x300+720+460")
        (cx, cy, cw, ch), (dx, dy, dw, dh), (sw, sh) = got["chat"], got["dialog"], got["screen"]
        (px, py, pw, ph), (fx, fy) = got["probe"], got["frames"][1][:2]
        where = f"chat={cx},{cy} {cw}x{ch} dialog={dx},{dy} {dw}x{dh} frame={fx},{fy} screen={sw}x{sh} probe={got['probe']}"
        self.assertGreater(dw / 2, sw - (cx + cw / 2), f"centring alone would run off the right {where}")
        self.assertGreaterEqual(min(dx - fx, dy - fy), 0, f"frame and title bar on screen {where}")
        self.assertLessEqual(dx + dw, sw, where)
        self.assertLessEqual(dy + dh, sh, where)
        # a wm may keep windows off the dock or menu bar, a probe past the corner shows how far
        edge = (min(sw, px + pw), min(sh, py + ph))
        self.assertEqual((dx + dw, dy + dh), edge, f"pushed back only as far as the usable screen edge {where}")


# keep short hashes reproducible so they contain both letters and digits
COMMIT_ENV = {"GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}


def code_repo(d):
    (d / "src").mkdir()
    (d / "src" / "lex.py").write_text("".join(f"x{i} = {i}\n" for i in range(1, 30)) +
                                      "def tokenize(s):\n    return s.split()\n")
    git = ["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git[:3], "init", "-q"], check=True, timeout=10)
    subprocess.run([*git, "add", "."], check=True, timeout=10)
    subprocess.run([*git, "commit", "-q", "-m", "Add the lexer"], check=True, timeout=10, env=os.environ | COMMIT_ENV)
    return subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()


class TestHover(unittest.TestCase):
    def setUp(self):
        import hover
        self.h = hover

    def bare(self, text):
        return [(text[a:b], ref) for a, b, ref in self.h.bare_refs(text)]

    def test_bare_refs_find_files_lines_and_hashes(self):
        got = self.bare("see chat.py:412, src/lex.py:3-9 and abc1234f. also notes.md and 0123456789abcdef0123")
        self.assertEqual(got, [("chat.py:412", ("file", "chat.py", 412, 412)),
                               ("src/lex.py:3-9", ("file", "src/lex.py", 3, 9)),
                               ("abc1234f", ("commit", "abc1234f")),
                               ("notes.md", ("file", "notes.md", 0, 0)),
                               ("0123456789abcdef0123", ("commit", "0123456789abcdef0123"))])

    def test_bare_refs_skip_numbers_words_and_urls(self):
        self.assertEqual(self.bare("took 1234567 ms, deadbeefcafe, v1.2 and https://x.org/a.py or a/b"), [])
        self.assertEqual(self.bare("abc123 is short, abcdef12345678901234567890123456789012345 too long"), [])
        self.assertEqual(self.bare("call hover.lookup() and abc1234f()"), [], "a call is a name, not a file or hash")

    def test_bare_refs_find_both_ends_of_a_range(self):
        self.assertEqual(self.bare("runs 49ba09d..1b7c40a"), [("49ba09d", ("commit", "49ba09d")),
                                                             ("1b7c40a", ("commit", "1b7c40a"))])
        self.assertEqual(self.bare("runs 49ba09d..def5678"), [("49ba09d", ("commit", "49ba09d")),
                                                             ("def5678", ("commit", "def5678"))])
        self.assertEqual(self.bare("abc1234..def5678"), [("abc1234", ("commit", "abc1234")),
                                                        ("def5678", ("commit", "def5678"))])
        self.assertEqual(self.bare("abc1234...def5678"), [("abc1234", ("commit", "abc1234")),
                                                         ("def5678", ("commit", "def5678"))])

    def test_bare_refs_keep_dotted_file_names_beside_ranges(self):
        self.assertEqual(self.bare("setup.py a.b.json ../x.py notes.md:12"),
                         [("setup.py", ("file", "setup.py", 0, 0)), ("a.b.json", ("file", "a.b.json", 0, 0)),
                          ("../x.py", ("file", "../x.py", 0, 0)), ("notes.md:12", ("file", "notes.md", 12, 12))])
        self.assertEqual(self.bare("see README.md... then"), [("README.md", ("file", "README.md", 0, 0))])
        self.assertEqual(self.bare("chat.py.. then"), [("chat.py", ("file", "chat.py", 0, 0))])

    def test_bare_names_are_code_shaped(self):
        got = self.h.bare_names("run test_click_commit_opens, then wait_ready. call tokenize() and hover.lookup() "
                                "on lexer.tokenize or wait_ready again", set(), 6)
        self.assertEqual(got, ["test_click_commit_opens", "wait_ready", "tokenize()", "hover.lookup()", "lexer.tokenize"])

    def test_bare_names_take_calls_with_arguments(self):
        got = self.h.bare_names("use type(self), then await_ready(n) or self.post(who, text)", set(), 6)
        self.assertEqual(got, ["type(self)", "await_ready(n)", "self.post(who, text)"])
        self.assertEqual(self.h.name_ref("self.post(who, text)"), ("ident", "post"))

    def test_bare_names_skip_words_urls_emotes_and_mentions(self):
        names = self.h.bare_names
        self.assertEqual(names("the parser fails on tokenize and Lexer, e.g. i.e. v1.2, _ and __init__", set(), 6), [])
        self.assertEqual(names("check the file(s) and match(es)", set(), 6), [], "a plural is prose, not a call")
        self.assertEqual(names("a note(a long aside, with commas)", set(), 6), [], "arguments are names, not prose")
        self.assertEqual(names("https://x.org/a?q=foo_bar www.foo_bar.org @wait_ready peepo_happy", {"peepo_happy"}, 6),
                         [])

    def test_bare_names_capped_per_message(self):
        text = " ".join(f"step_{i}" for i in range(9))
        self.assertEqual(self.h.bare_names(text, set(), 6), [f"step_{i}" for i in range(6)])
        self.assertEqual(self.h.bare_names(text, set(), 2), ["step_0", "step_1"])

    def test_bare_name_looks_up_its_last_part(self):
        self.assertEqual(self.h.name_ref("hover.lookup()"), ("ident", "lookup"))
        self.assertEqual(self.h.name_ref("wait_ready"), ("ident", "wait_ready"))

    def test_code_candidates_in_order(self):
        c = self.h.candidates
        self.assertEqual(c("chat.py:412"), [("file", "chat.py", 412, 412)])
        self.assertEqual(c("emotes.fit"), [("file", "emotes.fit", 0, 0), ("ident", "fit")])
        self.assertEqual(c("abc1234"), [("commit", "abc1234"), ("ident", "abc1234")])
        self.assertEqual(c("tokenize()"), [("ident", "tokenize")])
        self.assertEqual(c("await_ready(n)"), [("ident", "await_ready")])
        self.assertEqual(c("src/Makefile"), [("file", "src/Makefile", 0, 0)])
        self.assertEqual(c("git grep -n"), [])

    def test_span_of_numbered_lines(self):
        span = self.h.span
        self.assertEqual(span(100, 0, 0), (1, 12), "top of file without a line")
        self.assertEqual(span(100, 50, 50), (45, 56))
        self.assertEqual(span(100, 40, 60), (40, 51), "a long range starts at its first line")
        self.assertEqual(span(100, 40, 44), (37, 48))
        self.assertEqual(span(30, 29, 29), (19, 30), "stays inside the file")
        self.assertEqual(span(5, 3, 3), (1, 5))

    def test_replied_prefers_a_mention_of_the_sender(self):
        hist = [{"from": "bix", "text": "@ada lexer is yours", "ts": 1},
                {"from": "bix", "text": "tests green", "ts": 2},
                {"from": "cog", "text": "docs", "ts": 3},
                {"from": "ada", "text": "@bix on it", "ts": 4},
                {"from": "bix", "text": "later news", "ts": 5}]
        self.assertEqual(self.h.replied(hist, 3, "bix")["ts"], 1)
        hist[0]["text"] = "lexer is open"
        self.assertEqual(self.h.replied(hist, 3, "bix")["ts"], 2, "latest earlier one without a mention")
        hist[0]["to"] = "ada"
        self.assertEqual(self.h.replied(hist, 3, "bix")["ts"], 1, "a --to post counts as a mention")
        self.assertIsNone(self.h.replied(hist, 0, "cog"), "nothing earlier")
        boss = [{"from": "boss", "text": "@ada ship it", "ts": 1}, {"from": "boss", "text": "hm", "ts": 2},
                {"from": "ada", "text": "@THE_BOSS done", "ts": 3}]
        self.assertEqual(self.h.replied(boss, 2, "boss")["ts"], 1)
        self.assertEqual(self.h.replied([{"from": "ada", "text": "@ada me", "ts": 1}, boss[0]], 1, "ada")["ts"], 1)

    def test_place_by_cursor_flips_at_edges(self):
        place = self.h.place
        self.assertEqual(place(100, 100, 300, 200, 1024, 768), (116, 116, 300, 200))
        self.assertEqual(place(900, 100, 300, 200, 1024, 768), (584, 116, 300, 200), "flips left at the right edge")
        self.assertEqual(place(100, 700, 300, 200, 1024, 768), (116, 484, 300, 200), "flips up at the bottom")
        self.assertEqual(place(100, 300, 300, 760, 1024, 768), (116, 0, 300, 760), "too tall pins to the top")
        self.assertEqual(place(100, 100, 908, 652, 1024, 768), (116, 116, 908, 652), "an exact fit stays put")
        self.assertEqual(place(400, 100, 900, 200, 1024, 768), (0, 116, 900, 200), "wide frame pinned left")
        self.assertEqual(place(400, 100, 1300, 900, 1024, 768), (0, 0, 1024, 768), "capped to the screen")

    def test_clip_with_ellipsis(self):
        self.assertEqual(self.h.clip("abcdef", 4), "abc\u2026")
        self.assertEqual(self.h.clip("abcd", 4), "abcd")
        self.assertEqual(self.h.clip("a\tb", 8), "a   b", "tabs expand first")

    def test_syntax_tokens(self):
        got = self.h.syntax('def tokenize(s):  # split "x" 42')
        self.assertEqual(got, [("def", "kw"), (" ", None), ("tokenize", "name"), ("(s):  ", None),
                               ('# split "x" 42', "com")])
        got = self.h.syntax("x = 'a#b' + 12.5 if y else None  // c")
        self.assertEqual(got, [("x = ", None), ("'a#b'", "str"), (" + ", None), ("12.5", "num"), (" ", None),
                               ("if", "kw"), (" y ", None), ("else", "kw"), (" ", None), ("None", "kw"), ("  ", None),
                               ("// c", "com")])
        self.assertEqual(self.h.syntax("class Chat:"), [("class", "kw"), (" ", None), ("Chat", "name"), (":", None)])
        self.assertEqual(self.h.syntax("x2 = ifdef"), [("x2 = ifdef", None)], "words inside names stay plain")

    def test_shell_chip_tokens(self):
        sh = self.h.shell
        self.assertEqual(sh('codex exec -s workspace-write -o W.md -- "brief"'),
                         [("codex", "cmd"), (" exec ", None), ("-s", "flag"), (" workspace-write ", None),
                          ("-o", "flag"), (" ", None), ("W.md", "path"), (" ", None), ("--", "flag"), (" ", None),
                          ('"brief"', "str")])
        self.assertEqual(sh('swarm post --room r --as x "hi there"'),
                         [("swarm", "cmd"), (" post ", None), ("--room", "flag"), (" r ", None), ("--as", "flag"),
                          (" x ", None), ('"hi there"', "str")])
        self.assertEqual(sh("git show --stat HEAD~1"),
                         [("git", "cmd"), (" show ", None), ("--stat", "flag"), (" HEAD~1", None)])
        self.assertEqual(sh("python3 test_swarm.py"), [("python3", "cmd"), (" ", None), ("test_swarm.py", "path")])

    def test_shell_chip_values_numbers_and_pipes(self):
        self.assertEqual(self.h.shell("timeout 900 rg --max=12 --glob='*.py' -n foo src/ | head -n 5"),
                         [("timeout", "cmd"), (" ", None), ("900", "num"), (" rg ", None), ("--max", "flag"),
                          ("=", None), ("12", "val"), (" ", None), ("--glob", "flag"), ("=", None), ("'*.py'", "str"),
                          (" ", None), ("-n", "flag"), (" foo ", None), ("src/", "path"), (" | ", None),
                          ("head", "cmd"), (" ", None), ("-n", "flag"), (" ", None), ("5", "num")])
        self.assertEqual(self.h.shell("make PREFIX=/usr"),
                         [("make", "cmd"), (" PREFIX=", None), ("/usr", "val")])

    def test_shell_chip_leaves_refs_and_code_alone(self):
        for chip in ("tokenize", "src/lex.py:20", "chat.py", "abc1234f", "x = foo(1)", "def f(x):", "a == b",
                     " leading space"):
            self.assertIsNone(self.h.shell(chip), chip)

    def test_stat_bars(self):
        self.assertEqual(self.h.stat(" src/lex.py | 31 +++++---"),
                         [(" src/lex.py | 31 ", None), ("+++++", "add"), ("---", "del")])
        self.assertEqual(self.h.stat(" 1 file changed, 31 insertions(+)"), [(" 1 file changed, 31 insertions(+)", None)])
        self.assertEqual(self.h.stat(" a-b.py | 2 --"), [(" a-b.py | 2 ", None), ("--", "del")])

    def test_wrap_segments_by_width(self):
        measure = lambda piece, tag: len(piece) * (2 if tag == "b" else 1)
        got = self.h.wrap([("1:05 ", "dim"), ("ann:", "b"), (" one two three four", None)], measure, 18)
        self.assertEqual(got, [[("1:05 ", "dim"), ("ann:", "b"), (" one ", None)], [("two three four", None)]])
        self.assertEqual(self.h.wrap([("short", None)], measure, 16), [[("short", None)]])
        self.assertEqual(self.h.wrap([("abcdefghijkl", None)], measure, 5), [[("abcde", None)], [("fghij", None)],
                                                                             [("kl", None)]], "long words break")
        img = object()
        got = self.h.wrap([("ab cd ", None), (img, ()), (" ef", None)], lambda p, t: 6 if p is img else len(p), 10)
        self.assertEqual(got, [[("ab cd ", None)], [(img, ()), (" ef", None)]], "images wrap whole")

    def repo(self):
        d = Path(tempfile.mkdtemp(prefix="swarm-repo-"))
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        return d, code_repo(d)

    def test_private_paths(self):
        d, _ = self.repo()
        (d / "private.txt").write_text("dummy")
        (d / "alias.txt").symlink_to("private.txt")
        subprocess.run(["git", "-C", str(d), "add", "alias.txt"], check=True, timeout=10)
        for name in (".git/config", "private.txt", "alias.txt"):
            with self.subTest(name=name):
                self.assertIsNone(self.h.lookup(d, self.h.candidates(name)))

    def test_legacy_non_repo(self):
        with tempfile.TemporaryDirectory() as folder:
            d = Path(folder)
            (d / ".ssh").mkdir()
            (d / ".ssh/id_rsa").write_text("dummy")
            (d / "project.json").write_text(json.dumps({"dir": folder}))
            self.assertIsNone(self.h.lookup(d, self.h.candidates(".ssh/id_rsa")))
            self.assertIsNone(self.h.project(d))

    def test_binary_and_oversized_previews(self):
        d, _ = self.repo()
        for data in (b"PNG\0data", b"\x89PNG\r\n", b"x" * 1048577):
            with self.subTest(size=len(data)):
                (d / "src/lex.py").write_bytes(data)
                self.assertIsNone(self.h.lookup(d, self.h.candidates("lex.py")))

    def test_lookup_worker_recovers(self):
        import chat
        from unittest.mock import patch
        d, head = self.repo()
        worker = chat.Lookups(None, d)
        self.addCleanup(worker.stop)
        with patch.object(self.h, "git", side_effect=[head, None, RuntimeError("failed")]):
            for token in ("missing", "error"):
                worker.request(token, [("commit", head)])
                self.assertEqual(worker.done.get(timeout=2)[:2], (token, None))
        worker.request("next", self.h.candidates("lex.py"))
        self.assertEqual(worker.done.get(timeout=5)[1][1], "src/lex.py")

    def test_lookup_file_with_lines(self):
        d, _ = self.repo()
        kind, title, rows, _ = self.h.lookup(d, self.h.candidates("src/lex.py:20"))
        self.assertEqual((kind, title, len(rows)), ("file", "src/lex.py:20", 12))
        self.assertEqual(rows[0], ("15", "x15 = 15", False))
        self.assertEqual([r[1] for r in rows if r[2]], ["x20 = 20"])
        (d / "src" / "wide.py").write_text("y = '" + "w" * 300 + "'\n")
        subprocess.run(["git", "-C", str(d), "add", "src/wide.py"], check=True, timeout=10)
        _, _, rows, _ = self.h.lookup(d, self.h.candidates("src/wide.py"))
        self.assertEqual((len(rows[0][1]), rows[0][1][-1]), (self.h.WIDE, "\u2026"), "long lines end in an ellipsis")
        kind, title, rows, _ = self.h.lookup(d, self.h.candidates("lex.py"))
        self.assertEqual((kind, title, rows[0]), ("file", "src/lex.py", ("1", "x1 = 1", False)), "bare name found")
        self.assertIsNone(self.h.lookup(d, self.h.candidates("../../etc/passwd")), "stays under the project")
        self.assertIsNone(self.h.lookup(d, self.h.candidates("nope.py:3")))

    def test_lookup_commit_summary(self):
        d, head = self.repo()
        kind, title, rows, _ = self.h.lookup(d, self.h.candidates(head[:9]))
        self.assertEqual(kind, "commit")
        self.assertTrue(title.startswith(head[:7]) and " t " in title, title)
        self.assertEqual(rows[0][1], "Add the lexer")
        self.assertIn("src/lex.py", " ".join(r[1] for r in rows))
        self.assertIsNone(self.h.lookup(d, [("commit", "abc1234")]))

    def test_lookup_definition(self):
        d, _ = self.repo()
        kind, title, rows, _ = self.h.lookup(d, self.h.candidates("lexer.tokenize()"))
        self.assertEqual((kind, title), ("def", "src/lex.py:30"))
        self.assertEqual([r[1] for r in rows if r[2]], ["def tokenize(s):"])
        self.assertIsNone(self.h.lookup(d, self.h.candidates("nothing_here")))
        (d / "src" / "fit.py").write_text("def fit_size(w):\n    pass\n\n\ndef fit(path):\n    pass\n")
        subprocess.run(["git", "-C", str(d), "add", "."], check=True, timeout=10)
        self.assertEqual(self.h.lookup(d, self.h.candidates("fit"))[1], "src/fit.py:5", "whole word only")

    def test_lookup_names_what_a_click_opens(self):
        d, head = self.repo()
        self.assertEqual(self.h.lookup(d, self.h.candidates("lex.py:3"))[3], d.resolve() / "src" / "lex.py")
        self.assertEqual(self.h.lookup(d, self.h.candidates(head[:9]))[3], head, "the full hash")
        self.assertEqual(self.h.lookup(d, self.h.candidates("tokenize"))[3], d.resolve() / "src" / "lex.py",
                         "a definition opens its file")

    def test_inside_keeps_files_under_the_project(self):
        d, _ = self.repo()
        (d / "out.txt").symlink_to("/etc/hostname")
        subprocess.run(["git", "-C", str(d), "add", "out.txt"], check=True, timeout=10)
        self.assertEqual(self.h.inside(d, "src/lex.py"), d.resolve() / "src" / "lex.py")
        self.assertEqual(self.h.inside(d, "src/../src/lex.py"), d.resolve() / "src" / "lex.py")
        for rel in ("../x.py", "src/../../x.py", "/etc/hostname", "out.txt", "src", "nope.py"):
            self.assertIsNone(self.h.inside(d, rel), rel)
        self.assertIsNone(self.h.lookup(d, self.h.candidates("out.txt")), "a link out of the project stays text")

    def test_commit_url_from_github_remotes(self):
        url = self.h.commit_url
        want = "https://github.com/own-er/re.po/commit/abc1234"
        for remote in ("git@github.com:own-er/re.po.git", "git@github.com:own-er/re.po",
                       "https://github.com/own-er/re.po.git", "https://github.com/own-er/re.po/",
                       "ssh://git@github.com/own-er/re.po.git", "https://tok@github.com/own-er/re.po\n"):
            self.assertEqual(url(remote, "abc1234"), want, remote)
        for remote in ("git@gitlab.com:o/r.git", "https://github.com.evil.org/o/r", "https://github.com/o",
                       "/srv/git/r.git", "", "https://github.com/o/r/extra"):
            self.assertIsNone(url(remote, "abc1234"), remote)

    def test_on_origin_only_for_origin_branches(self):
        d, head = self.repo()
        self.assertFalse(self.h.on_origin(d, head), "nothing pushed")
        subprocess.run(["git", "-C", str(d), "update-ref", "refs/remotes/fork/main", head], check=True, timeout=10)
        self.assertFalse(self.h.on_origin(d, head), "another remote does not count")
        subprocess.run(["git", "-C", str(d), "update-ref", "refs/remotes/origin/main", head], check=True, timeout=10)
        self.assertTrue(self.h.on_origin(d, head))
        self.assertFalse(self.h.on_origin(d, "0" * 40), "unknown commit")

    def test_patch_capped(self):
        d, head = self.repo()
        text = self.h.patch(d, head).splitlines()
        self.assertTrue(text[0].startswith(f"commit {head}"), text[0])
        self.assertIn(" src/lex.py | 31 +++++++++++++++++++++++++++++++", text)
        self.assertIn("+def tokenize(s):", text)
        self.assertEqual(self.h.patch(d, head, 5).splitlines(), text[:5] + [f"[cut at 5 of {len(text)} lines]"])
        self.assertEqual(self.h.patch(d, head, len(text)).splitlines(), text, "no note when it fits")

    def test_lookup_prefers_the_shortest_path(self):
        d, _ = self.repo()
        (d / "src" / "deep" / "x").mkdir(parents=True)
        (d / "src" / "deep" / "x" / "lex.py").write_text("deep = 1\n")
        subprocess.run(["git", "-C", str(d), "add", "."], check=True, timeout=10)
        self.assertEqual(self.h.lookup(d, self.h.candidates("lex.py"))[1], "src/lex.py")
        self.assertEqual(self.h.lookup(d, self.h.candidates("x/lex.py"))[1], "src/deep/x/lex.py")

    def test_bare_refs_dotfiles_hyphens_deep_paths_and_punctuation(self):
        self.assertEqual(self.bare("my-file.py a-b/c-d/e-f/deep-file.py:12-34 pre-commit.yaml"),
                         [("my-file.py", ("file", "my-file.py", 0, 0)),
                          ("a-b/c-d/e-f/deep-file.py:12-34", ("file", "a-b/c-d/e-f/deep-file.py", 12, 34)),
                          ("pre-commit.yaml", ("file", "pre-commit.yaml", 0, 0))])
        self.assertEqual(self.bare('(chat.py), [src/lex.py:3-9]; "notes.md" \'hover.py\' chat.py! chat.py?'),
                         [("chat.py", ("file", "chat.py", 0, 0)),
                          ("src/lex.py:3-9", ("file", "src/lex.py", 3, 9)),
                          ("notes.md", ("file", "notes.md", 0, 0)),
                          ("hover.py", ("file", "hover.py", 0, 0)),
                          ("chat.py", ("file", "chat.py", 0, 0)),
                          ("chat.py", ("file", "chat.py", 0, 0))])
        self.assertEqual(self.bare("file:chat.py:42"), [("chat.py:42", ("file", "chat.py", 42, 42))])
        self.assertEqual(self.bare(".env.local .eslintrc.json src/.env.local .github/workflows/ci.yml"),
                         [(".env.local", ("file", ".env.local", 0, 0)),
                          (".eslintrc.json", ("file", ".eslintrc.json", 0, 0)),
                          ("src/.env.local", ("file", "src/.env.local", 0, 0)),
                          (".github/workflows/ci.yml", ("file", ".github/workflows/ci.yml", 0, 0))])
        self.assertEqual(self.bare("app.properties Localizable.xcstrings archive.7z"),
                         [("app.properties", ("file", "app.properties", 0, 0)),
                          ("Localizable.xcstrings", ("file", "Localizable.xcstrings", 0, 0)),
                          ("archive.7z", ("file", "archive.7z", 0, 0))])
        self.assertEqual(self.bare(r"/opt/proj/chat.py:10 src\lex.py:5 dist\swarm.exe"),
                         [("/opt/proj/chat.py:10", ("file", "/opt/proj/chat.py", 10, 10)),
                          (r"src\lex.py:5", ("file", r"src\lex.py", 5, 5)),
                          (r"dist\swarm.exe", ("file", r"dist\swarm.exe", 0, 0))])
        self.assertEqual(self.bare("main.zig docs.mdx nb.ipynb data.sqlite archive.tar.zst"),
                         [("main.zig", ("file", "main.zig", 0, 0)),
                          ("docs.mdx", ("file", "docs.mdx", 0, 0)),
                          ("nb.ipynb", ("file", "nb.ipynb", 0, 0)),
                          ("data.sqlite", ("file", "data.sqlite", 0, 0)),
                          ("archive.tar.zst", ("file", "archive.tar.zst", 0, 0))])
        self.assertEqual(self.bare("see www.example.com/a.py and git@github.com:larsoyd/swarm-chat.git"), [])
        self.assertEqual(self.bare("c++.cpp"), [], "plus before dot does not trigger a dotfile match")

    def test_bare_names_take_calls_with_literal_and_dotted_args(self):
        got = self.h.bare_names('call foo("x"), bar(a=1), and baz(x.y)', set(), 6)
        self.assertEqual(got, ['foo("x")', "bar(a=1)", "baz(x.y)"])
        self.assertEqual(self.h.name_ref("baz(x.y)"), ("ident", "baz"))

    def test_code_candidates_dotfiles_and_paths(self):
        c = self.h.candidates
        for name in (".gitignore", ".env", ".env.local", "src/.env.local", ".github/CODEOWNERS",
                     "app.properties", "archive.7z"):
            with self.subTest(name=name):
                self.assertIn(("file", name, 0, 0), c(name))
        self.assertEqual(c("a-b/c-d/deep-file.py:10-20"), [("file", "a-b/c-d/deep-file.py", 10, 20)])
        self.assertEqual(c("/tmp/foo/bar.py:5"), [("file", "/tmp/foo/bar.py", 5, 5)])
        self.assertEqual(c(r"src\lex.py:12"), [("file", r"src\lex.py", 12, 12)])

    def test_shell_chip_paths_lines_and_dotfiles(self):
        sh = self.h.shell
        self.assertEqual(sh("cat .gitignore .env.local"),
                         [("cat", "cmd"), (" ", None), (".gitignore", "path"), (" ", None), (".env.local", "path")])
        self.assertEqual(sh("rg foo hover.py:15 test_swarm.py:10-20"),
                         [("rg", "cmd"), (" foo ", None), ("hover.py:15", "path"), (" ", None),
                          ("test_swarm.py:10-20", "path")])
        self.assertEqual(sh("python3 a-b/c-d/run-test.py"),
                         [("python3", "cmd"), (" ", None), ("a-b/c-d/run-test.py", "path")])
        self.assertEqual(sh("SWARM_ROOT=/tmp/r python3 test_swarm.py"),
                         [("SWARM_ROOT=", None), ("/tmp/r", "val"), (" ", None), ("python3", "cmd"), (" ", None),
                          ("test_swarm.py", "path")])
        self.assertEqual(sh(r"dist\swarm.exe --room r"),
                         [(r"dist\swarm.exe", "cmd"), (" ", None), ("--room", "flag"), (" r", None)])

    def test_shell_chip_rejects_keywords_and_multiline(self):
        for code in ("import sys", "from x import y", "return True", "class Foo:",
                     "import os\nimport sys", "git status\ngit diff"):
            with self.subTest(code=code):
                self.assertIsNone(self.h.shell(code))

    def test_find_dot_slash_and_dotfiles(self):
        d, _ = self.repo()
        (d / ".gitignore").write_text("*.pyc\n")
        (d / ".env.local").write_text("KEY=1\n")
        (d / "a-b" / "c-d").mkdir(parents=True)
        (d / "a-b" / "c-d" / "deep-file.py").write_text("x = 1\n")
        subprocess.run(["git", "-C", str(d), "add", "."], check=True, timeout=10)
        self.assertEqual(self.h.find(d, "./src/lex.py"), "src/lex.py")
        self.assertEqual(self.h.find(d, str(d / "src" / "lex.py")), "src/lex.py")
        self.assertEqual(self.h.find(d, ".gitignore"), ".gitignore")
        self.assertEqual(self.h.find(d, ".env.local"), ".env.local")
        self.assertEqual(self.h.find(d, "deep-file.py"), "a-b/c-d/deep-file.py")


class TestChatSyntax(unittest.TestCase):
    def fake_chat(self, lookups=None, **cfg_over):
        import chat
        import settings
        c = chat.Chat.__new__(chat.Chat)
        c.cfg = {**settings.DEFAULTS, **cfg_over}
        c.emotes = types.SimpleNamespace(codes=set())
        c.lookups = lookups
        c.names = []
        return c

    def test_split_code_handles_fences_double_and_single_backticks(self):
        import chat
        self.assertEqual(chat.split_code("see `chat.py` and ``a `b` c``"),
                         [("see ", False), ("chat.py", True), (" and ", False), ("a `b` c", True)])
        self.assertEqual(chat.split_code("run:\n```python\ndef f(x):\n    return 1\n```\ndone"),
                         [("run:\n", False), ("def f(x):\n    return 1", True), ("\ndone", False)])
        self.assertEqual(chat.split_code("inline ```x = 1``` and `` alone"),
                         [("inline ", False), ("x = 1", True), (" and `` alone", False)])

    def test_powershell_in_prose(self):
        assignment = '$ErrorActionPreference="Stop"'
        command = "Add-Type -AssemblyName System.Windows.Forms"
        call = "[System.Windows.Forms.Clipboard]::SetImage([System.Drawing.Image]::FromFile($env:SWARM_PNG))"
        text = f"In powershell.exe use {assignment}, {command}, {call}, check=True and timeout=15."
        pieces = self.fake_chat().pieces(text)
        self.assertEqual("".join(part for part, tags in pieces), text)
        self.assertEqual([part for part, tags in pieces if "s:name" in tags],
                         ["$ErrorActionPreference", "[System.Windows.Forms.Clipboard]", "SetImage",
                          "[System.Drawing.Image]", "FromFile", "$env:SWARM_PNG"])
        self.assertIn(("Add-Type", ("code", "sh:cmd")), pieces)
        self.assertFalse(any("code" in tags for _, tags in self.fake_chat(code_style=False).pieces(text)))

    def test_applescript_and_windows_command_in_prose(self):
        script = "set the clipboard to (read (POSIX file (item 1 of argv)) as «class PNGf»)"
        text = f"Use AppleScript {script} inside on run argv. Windows use powershell.exe -STA with WinForms."
        pieces = self.fake_chat().pieces(text)
        self.assertEqual("".join(part for part, tags in pieces), text)
        self.assertEqual("".join(part for part, tags in pieces if "code" in tags),
                         script + "on run argv" + "powershell.exe -STA")
        self.assertIn(("set", ("code", "s:kw")), pieces)
        self.assertIn(("-STA", ("code", "sh:flag")), pieces)

    def test_pieces_bare_files_without_lookups(self):
        c = self.fake_chat()
        got = c.pieces("see chat.py, (hover.py), .gitignore, .env.local, and a-b/c-d/deep-file.py:10-20")
        styled = [(text, tags) for text, tags in got if tags]
        self.assertEqual(styled, [("chat.py", ("sh:path",)), ("hover.py", ("sh:path",)),
                                  (".gitignore", ("sh:path",)), (".env.local", ("sh:path",)),
                                  ("a-b/c-d/deep-file.py:10-20", ("sh:path",))])
        plain = c.pieces("visit https://x.org/a.py www.example.com/a.py git@github.com:o/r.git self.post a/b")
        self.assertTrue(all(tags == () for _, tags in plain), plain)

    def test_pieces_bare_vs_backticked_and_code_chips(self):
        seen = []
        class StubLookups:
            def request(self, token, refs):
                seen.append((token, refs))
                return ("file", token) if token in ("chat.py", "src/Makefile") else None

        c = self.fake_chat(lookups=StubLookups())
        got = c.pieces("bare chat.py src/Makefile vs `src/lex.py:20` `src/Makefile` `def f(x): return 42`")
        by_text = {}
        for text, tags in got:
            by_text.setdefault(text, []).append(tags)
        self.assertEqual(by_text["chat.py"], [("sh:path", "ref", "linked")])
        self.assertNotIn("src/Makefile", [t for t, tags in got if "sh:path" in tags])
        self.assertIn(("code", "ref"), by_text["src/lex.py:20"])
        self.assertIn(("code", "ref"), by_text["src/Makefile"])
        self.assertEqual(by_text["def"], [("code", "s:kw")])
        self.assertEqual(by_text["f"], [("code", "s:name")])
        self.assertEqual(by_text["return"], [("code", "s:kw")])
        self.assertEqual(by_text["42"], [("code", "s:num")])
        fenced = c.pieces("```python\nimport sys\ndef g():\n    return 1\n```")
        self.assertIn(("import", ("code", "s:kw")), fenced)
        self.assertIn(("def", ("code", "s:kw")), fenced)
        self.assertIn(("g", ("code", "s:name")), fenced)
        self.assertFalse(any("sh:cmd" in tags for _, tags in fenced), fenced)
        off = self.fake_chat(code_style=False)
        self.assertEqual(off.pieces("`chat.py` and hover.py"), [("`chat.py` and hover.py", ())])

    def test_backticked_lone_mention_renders_as_mention(self):
        import chat
        self.assertEqual(chat.split_code("hi `@moss`!"), [("hi @moss!", False)])
        self.assertEqual(chat.split_code("`` `@moss` `` and ```@moss```"),
                         [(" `@moss` ", True), (" and ", False), ("@moss", True)])
        c = self.fake_chat()
        self.assertEqual(c.pieces("hi `@moss` and `@THE_BOSS`!"),
                         [("hi ", ()), ("@moss", ("at", "n:moss")), (" and ", ()),
                          ("@THE_BOSS", ("at", "n:boss")), ("!", ())])
        cmd = c.pieces("`swarm post --to @moss` `@app.route` `a@b`")
        self.assertFalse(any("at" in tags or "n:moss" in tags for _, tags in cmd), cmd)
        self.assertTrue(all("code" in tags for text, tags in cmd if text.strip()), cmd)


class TestSyntaxGapCatcher(unittest.TestCase):
    def fake_chat(self, lookups=None, **cfg_over):
        import chat
        import settings
        c = chat.Chat.__new__(chat.Chat)
        c.cfg = {**settings.DEFAULTS, **cfg_over}
        c.emotes = types.SimpleNamespace(codes=set())
        c.lookups = lookups
        c.names = []
        return c

    def test_all_fence_langs_resolve_and_text_fence_stays_plain(self):
        import chat
        import hover
        c = self.fake_chat()
        plain = c.pieces("```text if a in b or c```")
        self.assertEqual(plain, [("if a in b or c", ("code",))])
        if hover._pyg_lex is not None:
            for lang in sorted(chat.FENCE_LANGS):
                with self.subTest(lang=lang):
                    if lang not in ("txt", "text"):
                        self.assertIsNotNone(hover._lexer(lang=lang), f"missing Pygments lexer for {lang}")
                    toks = hover.syntax("x = 1", lang=lang)
                    self.assertEqual("".join(p for p, _ in toks), "x = 1")

    def test_systematic_gap_invariants(self):
        import hover
        class StubLookups:
            def request(self, token, refs):
                return None

        c = self.fake_chat(lookups=StubLookups())
        # URLs never get // treated as a comment
        url_pieces = c.pieces("`https://example.com/a/b` and `http://localhost:8080/x`")
        self.assertFalse(any("s:com" in tags for _, tags in url_pieces), url_pieces)
        # Calls/keywords with IDENT candidates still keep ref + syntax colours
        call_pieces = c.pieces('`foo("hi", 42)` and `return`')
        self.assertIn(('"hi"', ("code", "ref", "s:str")), call_pieces)
        self.assertIn(("42", ("code", "ref", "s:num")), call_pieces)
        self.assertIn(("return", ("code", "ref", "s:kw")), call_pieces)
        # Math and prose never trigger sh:cmd
        for non_shell in ("`1 + 2`", "`see the docs/FEATURES.md`", "`check chat.py and hover.py`"):
            got = c.pieces(non_shell)
            self.assertFalse(any("sh:cmd" in tags for _, tags in got), (non_shell, got))
        # Subshells and parameter expansions stay shell chips
        sub = c.pieces("`echo $(date) && ls ${HOME}`")
        self.assertIn(("echo", ("code", "sh:cmd")), sub)
        self.assertIn(("$(date)", ("code", "sh:val")), sub)
        self.assertIn(("ls", ("code", "sh:cmd")), sub)
        self.assertIn(("${HOME}", ("code", "sh:val")), sub)
        # Single-line fence strips lang without turning it into sh:cmd
        py_one = c.pieces("```python x = 1```")
        self.assertEqual("".join(p for p, _ in py_one), "x = 1")
        sql_one = c.pieces("```sql SELECT id FROM users WHERE active = 1 -- active```")
        self.assertFalse(any("sh:cmd" in tags for _, tags in sql_one), sql_one)
        self.assertIn(("1", ("code", "s:num")), sql_one)
        if hover._pyg_lex is not None:
            self.assertIn(("SELECT", ("code", "s:kw")), sql_one)
            self.assertIn(("-- active", ("code", "s:com")), sql_one)
            rust = c.pieces("`fn f<'a, 'b>(x: &'a str) { /* c */ }`")
            self.assertFalse(any("s:str" in tags for _, tags in rust), rust)
            self.assertIn(("/* c */", ("code", "s:com")), rust)
            diff = c.pieces("```diff\n@@ -1,2 +1,2 @@\n-old\n+new\n```")
            self.assertIn(("-old", ("code", "s:del")), diff)
            self.assertIn(("+new", ("code", "s:add")), diff)
            py_multi = c.pieces('```py\nf"hi {name}" + """multi\nline"""\n```')
            self.assertIn(('"""multi\nline"""', ("code", "s:str")), py_multi)
        hex_js = c.pieces("`let x = 0xff; // hex`")
        self.assertIn(("0xff", ("code", "s:num")), hex_js)
        self.assertIn(("// hex", ("code", "s:com")), hex_js)
        # Python 'with' must not route to SqlLexer, while SQL CTE 'WITH x AS (' does
        py_with = c.pieces('`with open("x") as f:`')
        self.assertIn(("with", ("code", "s:kw")), py_with)
        self.assertIn(("as", ("code", "s:kw")), py_with)
        self.assertIn(('"x"', ("code", "s:str")), py_with)
        sql_cte = c.pieces("`WITH cte AS (SELECT 1)`")
        if hover._pyg_lex is not None:
            self.assertIn(("SELECT", ("code", "s:kw")), sql_cte)
            cpp_one = c.pieces("```c++ int x = 0xff;```")
            self.assertEqual("".join(p for p, _ in cpp_one), "int x = 0xff;")
            self.assertIn(("int", ("code", "s:kw")), cpp_one)
            self.assertIn(("0xff", ("code", "s:num")), cpp_one)
            cs_one = c.pieces('```c# string s = "ok";```')
            self.assertEqual("".join(p for p, _ in cs_one), 'string s = "ok";')
            self.assertIn(('"ok"', ("code", "s:str")), cs_one)
        ps_cmd = c.pieces('Run powershell.exe -NoProfile -Command "Get-Date" or git status.')
        self.assertIn(('"Get-Date"', ("code", "sh:str")), ps_cmd)
        self.assertNotIn(("git", ("code", "sh:cmd")), ps_cmd)

    def test_repo_corpus_conservation_and_stdlib_oracle(self):
        import io
        import tokenize
        import chat
        import hover
        c = self.fake_chat()
        docs = [HERE / name for name in ("README.md", "CHANGELOG.md", "SKILL.md", "RELEASING.md")]
        corpus = "\n".join(p.read_text(encoding="utf-8") for p in docs if p.exists())
        spans = chat.split_spans(corpus)
        self.assertGreater(len(spans), 100)
        for piece, is_code, lang in spans:
            if not is_code:
                continue
            rendered = c.code(piece, lang)
            self.assertEqual("".join(p for p, _ in rendered), piece, f"lost text in {piece!r}")
            if hover.URL.fullmatch(piece):
                self.assertFalse(any("s:com" in tags for _, tags in rendered), rendered)
        # Differential check against Python stdlib tokenize for Python strings, numbers, and comments
        py_sample = 'def g(x):\n    msg = "hi"\n    return 42 + 0x10  # done\n'
        std_kinds = {}
        for tok in tokenize.generate_tokens(io.StringIO(py_sample).readline):
            if tok.type == tokenize.STRING:
                std_kinds[tok.string] = "str"
            elif tok.type == tokenize.NUMBER:
                std_kinds[tok.string] = "num"
            elif tok.type == tokenize.COMMENT:
                std_kinds[tok.string] = "com"
        got = dict(hover.syntax(py_sample, lang="python"))
        for text, want in std_kinds.items():
            self.assertEqual(got.get(text), want, (text, got))
        # Hover syntax_lines preserves multiline strings and clip_segments keeps bounds
        lines = ['"""', 'inside docstring', '"""', "x = 1"]
        hl = hover.syntax_lines(lines, filename="src/lex.py")
        self.assertEqual(len(hl), 4)
        if hover._pyg_lex is not None:
            self.assertEqual(hl[1], [("inside docstring", "str")])
        clipped = hover.clip_segments([("abcdef", "kw"), ("ghijkl", "str")], 8)
        self.assertEqual("".join(p for p, _ in clipped), "abcdefg\u2026")

    def test_no_pygments_fallback_invariants(self):
        import hover
        c = self.fake_chat()
        saved = hover._pyg_lex
        hover._pyg_lex = None
        hover._lexer.cache_clear()
        try:
            for s in ("`https://example.com/a/b`", "`1 + 2`", "`let x = 0xff; // hex`",
                      "`fn f<'a, 'b>(x: &'a str) { /* c */ }`", "```text if a in b```"):
                pieces = c.pieces(s)
                self.assertTrue(pieces, s)
            self.assertFalse(any("s:com" in tags for _, tags in c.pieces("`https://example.com/a/b`")))
            self.assertIn(("0xff", ("code", "s:num")), c.pieces("`let x = 0xff`"))
            self.assertFalse(any("s:str" in tags for _, tags in c.pieces("`fn f<'a, 'b>(x: &'a str) {}`")))
            self.assertEqual(c.pieces("```text if a in b```"), [("if a in b", ("code",))])
            self.assertFalse(any("sh:cmd" in tags for _, tags in c.pieces("`1 + 2` and `see the docs/a.md`")))
        finally:
            hover._pyg_lex = saved
            hover._lexer.cache_clear()


class TestBadges(unittest.TestCase):
    def test_job_badges(self):
        import emotes
        for name, badges in emotes.JOB_BADGES.items():
            self.assertTrue(set(badges) <= set(emotes.BADGES), (name, badges))

    def test_clanker_after_job_badge(self):
        import emotes
        import settings
        want = {"boss": ["broadcaster"], "manager": ["moderator", "clanker-manager"],
                "pixel": ["artist", "clanker-pixel"], "ferris": ["turbo", "clanker-ferris"],
                "scout": ["partner", "clanker-scout"], "otter": ["turbo", "clanker-otter"],
                "nobody": ["clanker-default"], "rivet": ["clanker-rivet"], "bolt": ["clanker-bolt"],
                "Pixel": ["clanker-default"]}
        self.assertEqual({n: emotes.badges_for(n, settings.DEFAULTS) for n in want}, want)

    def test_boss_badge_choices(self):
        import emotes
        import settings
        self.assertEqual(settings.CHOICES["boss_badge"], ["none", *emotes.BADGES])
        self.assertEqual(settings.CHOICES["boss_clanker"], ["none", *emotes.CLANKERS])
        self.assertIn("boss", emotes.CLANKERS)
        self.assertEqual({k: settings.DEFAULTS[k] for k in ("boss_badge", "boss_clanker", "boss_clanker_image")},
                         {"boss_badge": "broadcaster", "boss_clanker": "none", "boss_clanker_image": ""})
        self.assertEqual({settings.SPEC[k][1] for k in ("boss_badge", "boss_clanker", "boss_clanker_image")}, {"You"})

    def test_boss_badges_follow_settings(self):
        import emotes
        import settings
        cases = {("broadcaster", "none"): ["broadcaster"], ("moderator", "boss"): ["moderator", "clanker-boss"],
                 ("none", "pixel"): ["clanker-pixel"], ("vip", "none"): ["vip"], ("none", "none"): []}
        for (job, bot), want in cases.items():
            cfg = dict(settings.DEFAULTS, boss_badge=job, boss_clanker=bot)
            self.assertEqual(emotes.badges_for("boss", cfg), want, (job, bot))

    def test_boss_settings_leave_agents_alone(self):
        import emotes
        import settings
        own = self.own_png()
        cfg = dict(settings.DEFAULTS, boss_badge="none", boss_clanker="boss", boss_clanker_image=str(own))
        self.assertEqual([emotes.badges_for(n, cfg) for n in ("pixel", "nobody", "rivet")],
                         [["artist", "clanker-pixel"], ["clanker-default"], ["clanker-rivet"]])

    def own_png(self, data=None):
        from PIL import Image
        d = tempfile.mkdtemp(prefix="swarm-own-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = Path(d, "me.png")
        if data is None:
            Image.new("RGBA", (40, 40), (200, 10, 90, 255)).save(path)
        else:
            path.write_bytes(data)
        return path

    def test_own_clanker_image_replaces_the_variant(self):
        import emotes
        import settings
        own = self.own_png()
        typed = own.parent / ".." / own.parent.name / own.name
        for bot in ("none", "pixel"):
            cfg = dict(settings.DEFAULTS, boss_clanker=bot, boss_clanker_image=str(typed))
            # the setting is stored as typed, badges use the real path
            self.assertEqual(emotes.badges_for("boss", cfg), ["broadcaster", str(own.resolve())])
        self.assertEqual([emotes.badge_source(str(own), px) for px in (18, 72)], [str(own)] * 2)

    def test_missing_or_broken_own_image_falls_back_to_the_variant(self):
        import contextlib
        import io
        import emotes
        import settings
        broken = self.own_png(b"not a png")
        missing = broken.with_name("gone.png")
        for path in (missing, broken):
            err = io.StringIO()
            for bot, want in (("boss", ["broadcaster", "clanker-boss"]), ("none", ["broadcaster"])):
                with contextlib.redirect_stderr(err):
                    got = emotes.badges_for("boss", dict(settings.DEFAULTS, boss_clanker=bot, boss_clanker_image=str(path)))
                self.assertEqual(got, want, (path.name, bot))
            # one line per file, not one per chat line
            lines = re.findall(rf"\[badge\] own image unreadable path={re.escape(str(path.resolve()))} err=\w+", err.getvalue())
            self.assertEqual(len(lines), 1, err.getvalue())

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

    def test_local_sources_are_files(self):
        import emotes
        self.assertTrue(emotes.local(emotes.badge_source("clanker-otter", 18)))
        self.assertTrue(emotes.local(str(Path(tempfile.gettempdir(), "shot.png").resolve())))
        self.assertFalse(emotes.local(emotes.badge_source("moderator", 18)))
        self.assertFalse(emotes.local("https://cdn.7tv.app/emote/e1/2x.webp"))


@unittest.skipIf(swarmlib.WINDOWS or swarmlib.MACOS, "desktop entries are a linux dock thing")
class TestDesktopEntry(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="swarm-xdg-"))
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)

    def entry(self):
        lines = (self.home / "applications" / "swarm-chat.desktop").read_text().splitlines()
        self.assertEqual(lines[0], "[Desktop Entry]")
        return dict(line.split("=", 1) for line in lines[1:])

    def test_entry_names_the_window_class_and_icon(self):
        swarmlib.install_desktop(self.home, "/opt/my tools/swarm")
        keys = self.entry()
        self.assertEqual({k: keys.get(k) for k in ("Type", "Icon", "StartupWMClass", "NoDisplay", "Exec")},
                         {"Type": "Application", "Icon": "swarm-chat", "StartupWMClass": "Swarm-chat",
                          "NoDisplay": "true", "Exec": '"/opt/my tools/swarm" start'})
        self.assertTrue(keys.get("Name"))

    def test_icons_are_the_default_clanker(self):
        swarmlib.install_desktop(self.home, "/opt/swarm")
        for px in (36, 72):
            got = self.home / "icons" / "hicolor" / f"{px}x{px}" / "apps" / "swarm-chat.png"
            self.assertEqual(got.read_bytes(), (HERE / "badges" / f"clanker-default-{px}.png").read_bytes(), px)

    def test_second_install_writes_nothing(self):
        self.assertEqual(swarmlib.install_desktop(self.home, "/opt/swarm"), 3)
        stamps = {p: p.stat().st_mtime_ns for p in self.home.rglob("*") if p.is_file()}
        self.assertEqual(swarmlib.install_desktop(self.home, "/opt/swarm"), 0)
        self.assertEqual({p: p.stat().st_mtime_ns for p in self.home.rglob("*") if p.is_file()}, stamps)

    def test_moved_install_rewrites_the_entry(self):
        swarmlib.install_desktop(self.home, "/opt/swarm")
        self.assertEqual(swarmlib.install_desktop(self.home, "/srv/swarm"), 1)
        self.assertEqual(self.entry()["Exec"], '"/srv/swarm" start')

    def test_data_home_follows_xdg(self):
        with unittest.mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.home)}):
            self.assertEqual(swarmlib.data_home(), self.home)
        with unittest.mock.patch.dict(os.environ, {"XDG_DATA_HOME": ""}):
            self.assertEqual(swarmlib.data_home(), Path.home() / ".local" / "share")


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


FROZEN_EXE = os.environ.get("SWARM_EXE")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def install_skill(dest, version, note=None):
    if FROZEN_EXE:
        shutil.copytree(Path(FROZEN_EXE).parent, dest)
    else:
        dest.mkdir()
        for name in ["swarm", *(f.name for f in HERE.glob("*.py") if f.name != "test_swarm.py")]:
            shutil.copy2(HERE / name, dest)
        shutil.copytree(HERE / "badges", dest / "badges")
        for name in ("SKILL.md", "README.md", "LICENSE"):
            shutil.copy2(HERE / name, dest)
    (dest / "VERSION").write_text(f"{version}\n")
    if note:
        (dest / "SKILL.md").write_text(note)
    return dest


def serve_release(test, tmp, version, digest=None, extra=None):
    # a local stand-in for the GitHub latest release document and its assets, returns its url
    site = tmp / "site"
    site.mkdir()
    staged = install_skill(tmp / "staged", version, note=f"new {version}")
    name = f"swarm-chat-{version}-{'windows' if FROZEN_EXE else 'skill'}.zip"
    with zipfile.ZipFile(site / name, "w") as z:
        for path in sorted(staged.rglob("*")):
            z.write(path, path.relative_to(staged).as_posix())
        for arc, data in (extra or {}).items():
            z.writestr(arc, data)
    digest = digest or hashlib.sha256((site / name).read_bytes()).hexdigest()
    (site / "SHA256SUMS").write_text(f"{digest}  {name}\n")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=site))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    base = f"http://127.0.0.1:{server.server_port}"
    (site / "latest").write_text(json.dumps({"tag_name": f"v{version}", "html_url": f"{base}/page", "assets": [
        {"name": n, "browser_download_url": f"{base}/{n}"} for n in (name, "SHA256SUMS")]}))
    return f"{base}/latest"


class TestUpdate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="swarm-update-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.skill = install_skill(self.tmp / "skill", "0.5.0")
        self.env = dict(os.environ, SWARM_ROOT=str(self.tmp / "rooms"), SWARM_CONFIG=str(self.tmp / "settings.json"))
        self.env.pop("SWARM_OFFLINE", None)

    def swarm(self, *args, skill=None, **kw):
        skill = skill or self.skill
        exe = [str(skill / "swarm.exe")] if FROZEN_EXE else [sys.executable, str(skill / "swarm")]
        return subprocess.run([*exe, *args], capture_output=True, text=True, env=self.env, timeout=60, **kw)

    def serve(self, version, digest=None, extra=None):
        self.env["SWARM_UPDATE_URL"] = serve_release(self, self.tmp, version, digest, extra)

    def unchanged(self):
        self.assertEqual((self.skill / "VERSION").read_text(), "0.5.0\n")
        self.assertEqual((self.skill / "SKILL.md").read_bytes(), (HERE / "SKILL.md").read_bytes())

    def test_check_names_a_newer_release_and_changes_nothing(self):
        self.serve("0.6.0")
        r = self.swarm("update", "--check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("[update] current=0.5.0 latest=0.6.0 available=yes", r.stdout)
        self.unchanged()

    def test_update_replaces_files_while_a_swarm_command_runs(self):
        self.serve("0.6.0")
        notes = self.skill / "my-notes.txt"
        notes.write_text("keep")
        self.assertEqual(self.swarm("start", "--room", "u", "--no-window").returncode, 0)
        exe = [str(self.skill / "swarm.exe")] if FROZEN_EXE else [sys.executable, str(self.skill / "swarm")]
        busy = subprocess.Popen([*exe, "watch", "--room", "u", "--wait", "20"], env=self.env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(busy.wait, 30)
        self.addCleanup(busy.kill)
        time.sleep(1)
        r = self.swarm("update")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("[update] installed version=0.6.0", r.stdout)
        self.assertEqual((self.skill / "VERSION").read_text(), "0.6.0\n")
        self.assertEqual((self.skill / "SKILL.md").read_text(), "new 0.6.0")
        self.assertEqual(notes.read_text(), "keep")
        if not FROZEN_EXE:
            self.assertTrue(os.access(self.skill / "swarm", os.X_OK))
        busy.kill()
        busy.wait(30)
        r = self.swarm("update")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("current=0.6.0 latest=0.6.0 available=no", r.stdout)
        self.assertEqual([p.name for p in self.skill.rglob("*-update")], [])

    def test_same_or_older_release_is_not_offered(self):
        self.serve("0.4.9")
        r = self.swarm("update")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("current=0.5.0 latest=0.4.9 available=no", r.stdout)
        self.unchanged()

    def test_checksum_mismatch_is_refused(self):
        self.serve("0.6.0", digest="0" * 64)
        r = self.swarm("update")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused: checksum mismatch", r.stderr)
        self.unchanged()

    def test_payload_escaping_the_skill_is_refused(self):
        self.serve("0.6.0", extra={"../escaped.txt": "x"})
        r = self.swarm("update")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refused: unsafe path '../escaped.txt'", r.stderr)
        self.assertFalse((self.tmp / "escaped.txt").exists())
        self.unchanged()

    def test_checkout_without_version_is_refused(self):
        self.serve("0.6.0")
        (self.skill / "VERSION").unlink()
        r = self.swarm("update", "--check")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("is not an installed release", r.stderr)

    def test_git_checkout_with_version_is_refused(self):
        self.serve("0.6.0")
        (self.skill / ".git").mkdir()
        r = self.swarm("update")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("is not an installed release", r.stderr)
        self.unchanged()


def _pdeathsig(parent_pid):
    if sys.platform != "linux":
        return
    import ctypes
    libc = ctypes.CDLL(None)
    if hasattr(libc, "prctl"):
        libc.prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG = 1
    if os.getppid() != parent_pid:
        os.kill(os.getpid(), signal.SIGTERM)


class Xvfb:
    def __enter__(self):
        r, w = os.pipe()
        preexec = functools.partial(_pdeathsig, os.getpid()) if sys.platform == "linux" else None
        self.proc = subprocess.Popen(["timeout", "300", "Xvfb", "-displayfd", str(w), "-screen", "0", "1024x768x24",
                                      "-nolisten", "tcp"], pass_fds=(w,), start_new_session=True,
                                     preexec_fn=preexec, stderr=subprocess.DEVNULL)
        os.close(w)
        self.pgid = self.proc.pid
        ready, _, _ = select.select([r], [], [], 10)
        if not ready:
            self.__exit__()
            raise RuntimeError("xvfb gave no display within 10s")
        raw = os.read(r, 32).decode().strip()
        os.close(r)
        if not raw:
            self.__exit__()
            raise RuntimeError("xvfb exited without giving a display")
        self.display = ":" + raw
        return self

    def __exit__(self, *exc):
        try:
            os.killpg(self.pgid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(self.pgid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.proc.wait(timeout=5)


@contextmanager
def gui_display():
    # windows and macos open real windows, linux gets a private xvfb
    if swarmlib.WINDOWS or swarmlib.MACOS:
        yield ""
        return
    with Xvfb() as x:
        yield x.display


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
    env = dict(os.environ, SWARM_ROOT=root, DISPLAY=display, KDE_DEBUG="1", SWARM_EMOTE_CACHE=str(cache),
               SWARM_CONFIG=str(Path(root, "settings.json")), XDG_DATA_HOME=str(Path(root, "share")))
    env.pop("WAYLAND_DISPLAY", None)
    return env


def window_ids(display, name):
    r = subprocess.run(["xdotool", "search", "--name", name], capture_output=True, text=True,
                       env=dict(os.environ, DISPLAY=display), timeout=10)
    return r.stdout.split()


def wait_for(cond, secs, what, every=0.02):
    deadline = time.monotonic() + max(0, secs)
    while True:
        if cond():
            return
        if time.monotonic() >= deadline:
            raise AssertionError(f"timeout after {secs}s waiting for {what}")
        time.sleep(every)


def chat_pid(pgid):
    out = subprocess.run(["ps", "-e", "-o", "pid=,pgid=,args="], capture_output=True, text=True, timeout=10).stdout
    pids = [int(l.split()[0]) for l in out.splitlines()
            if l.split()[1] == str(pgid) and "python" in l.split()[2] and "chat.py" in l]
    return pids[0] if len(pids) == 1 else pids


def pgid_alive(pgid):
    if not pgid or pgid <= 0:
        return False
    try:
        os.kill(-pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def window_alive(meta):
    if swarmlib.WINDOWS:
        return swarmlib.started(meta["pid"]) == meta["started"]
    return pgid_alive(meta["pgid"])


class TestWindowLife(unittest.TestCase):
    # start, end and stop without driving the window, so this runs on windows too
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="swarm-life-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        display = ""
        if not (swarmlib.WINDOWS or swarmlib.MACOS):
            x = Xvfb().__enter__()
            self.addCleanup(x.__exit__)
            display = x.display
        self.env = gui_env(self.root, display)

    def start(self, cmd=CMD, wait_ready=False):
        args = [*cmd, "start", "--room", "life"]
        if wait_ready:
            args.append("--wait-ready")
        r = subprocess.run(args, capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        meta = json.loads(Path(self.root, "life", "window.json").read_text())
        self.addCleanup(lambda: window_alive(meta) and run("stop", "--room", "life", env=self.env))
        self.log = Path(self.root, "life", "window.log")
        if wait_ready:
            self.assertIn("[chat] ready", self.log.read_text(errors="replace"))
            self.assertIn("[swarm] window ready", r.stdout)
        else:
            wait_for(lambda: "[chat] ready" in self.log.read_text(errors="replace"), 30, f"ready line in {self.log}")
        return meta

    def test_wait_ready(self):
        meta = self.start(wait_ready=True)
        self.assertEqual(run("end", "--room", "life", env=self.env).returncode, 0)
        self.wait_exit(meta, 15, "end")

    @unittest.skipIf(swarmlib.WINDOWS or swarmlib.MACOS, "requires an X display")
    def test_wait_ready_rejects_old_log_when_launch_fails(self):
        room = Path(self.root, "old")
        room.mkdir()
        log = room / "window.log"
        log.write_text("[chat] ready messages=0\n")
        r = run("start", "--room", "old", "--wait-ready", env=dict(self.env, DISPLAY=""))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("window exited", r.stderr)
        self.assertIn(str(log), r.stderr)
        self.assertNotIn("window ready", r.stdout)

    def test_ready_after_history_and_map(self):
        Path(self.root, "life").mkdir()
        Path(self.root, "life", "chat.jsonl").write_text("")
        self.assertEqual(run("post", "--room", "life", "--as", "ada", "said early", env=self.env).returncode, 0)
        self.start()
        log = self.log.read_text(errors="replace")
        self.assertLess(log.index("shown ada: said early"), log.index("[chat] ready messages=1"), log)

    def wait_exit(self, meta, secs, why):
        try:
            wait_for(lambda: not window_alive(meta), secs, f"window exit after {why}")
        except AssertionError as e:
            raise AssertionError(f"{e}, window.log:\n{self.log.read_text(errors='replace')[-2000:]}") from None

    def test_window_icon_set(self):
        self.start()
        sizes = "32,16" if swarmlib.WINDOWS else "72,36"
        self.assertIn(f"[chat] icon badge=clanker-default sizes={sizes}", self.log.read_text(errors="replace"))

    def test_clanker_badge_loads_from_disk(self):
        self.start()
        self.assertEqual(run("post", "--room", "life", "--as", "otter", "fresh paint", env=self.env).returncode, 0)
        wait_for(lambda: "loaded key=badge:clanker-otter" in self.log.read_text(errors="replace"), 15,
                 f"clanker badge in {self.log}")
        self.assertNotIn("render failed", self.log.read_text(errors="replace"))

    def test_reload_then_stop(self):
        # edits go to a copy so the user's live window never reloads from a test
        skill = Path(self.root, "skill")
        shutil.copytree(HERE, skill, ignore=shutil.ignore_patterns("__pycache__", ".git", "build", "dist"))
        old = self.start([sys.executable, str(skill / "swarm")])
        self.assertEqual(run("post", "--room", "life", "--as", "ada", "before the reload", env=self.env).returncode, 0)
        wait_for(lambda: "shown ada: before the reload" in self.log.read_text(errors="replace"), 15, "first message")
        bump = time.time() + 5
        os.utime(skill / "swarmlib.py", (bump, bump))
        wait_for(lambda: self.log.read_text(errors="replace").count("shown ada: before the reload") == 2, 30,
                 f"history replayed after reload in {self.log}")
        self.assertEqual(json.loads(Path(self.root, "life", "window.json").read_text()), old)
        r = run("stop", "--room", "life", env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.wait_exit(old, 10, "stop after reload")
        self.assertNotIn("Traceback", self.log.read_text(errors="replace"))

    def test_end_closes_window(self):
        meta = self.start()
        self.assertEqual(run("end", "--room", "life", env=self.env).returncode, 0)
        self.wait_exit(meta, 15, "end")

    def test_stop_kills_window(self):
        meta = self.start()
        r = run("stop", "--room", "life", env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("[swarm] stopped", r.stdout)
        self.wait_exit(meta, 10, "stop")


MAGENTA = lambda p: p[0] > 200 and p[1] < 60


def near(p, colour, tol=12):
    # glyph cores only, anti-aliasing shifts exact colours between font builds
    return all(abs(a - int(colour[i:i + 2], 16)) <= tol for a, i in zip(p, (1, 3, 5)))
CYAN = lambda p: p[0] < 60 and p[1] > 200 and p[2] > 200


@unittest.skipIf(swarmlib.WINDOWS or swarmlib.MACOS, "drives the window with xdotool on xvfb")
class TestWindow(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="swarm-gui-")
        os.environ["SWARM_ROOT"] = self.root
        self.x = Xvfb().__enter__()
        self.env = gui_env(self.root, self.x.display)
        self.env["SWARM_POLL_MS"] = "30"
        self.env["SWARM_TEST_PAINT"] = "1"
        self.env["SWARM_HOVER_MS"] = "30"

    def wait_painted(self, marker, secs=10, what=None, start=0, after=None):
        def ready():
            log = self.wlog()[start:]
            if callable(marker):
                if not marker(log):
                    return False
                pos = log.rfind(after) if after else -1
                return pos >= 0 and log.rfind("[chat] painted") > pos
            need = (marker,) if isinstance(marker, str) else marker
            return all(m in log for m in need) and log.rfind("[chat] painted") > max(log.rfind(m) for m in need)
        wait_for(ready, secs, what or str(marker))

    def tearDown(self):
        meta = Path(self.root, "g", "window.json")
        if meta.exists() and pgid_alive(json.loads(meta.read_text())["pgid"]):
            run("stop", "--room", "g", env=self.env)
        self.x.__exit__()
        shutil.rmtree(self.root, ignore_errors=True)

    def start(self, *extra, cwd=None, instant=True):
        # most tests want lines on screen at once, the typing delay has its own tests
        cfg = Path(self.env["SWARM_CONFIG"])
        if instant:
            cfg.write_text(json.dumps({"chat_delay": False, **(json.loads(cfg.read_text()) if cfg.exists() else {})}))
        r = run("start", "--room", "g", *extra, env=self.env, cwd=cwd)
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
        self.wait_painted("shown THE_BOSS: typed by hand", 5, "boss message painted")
        subprocess.run(["import", "-display", self.x.display, "-window", "root", SHOT], timeout=20, check=True)
        self.assertTrue(Path(SHOT).stat().st_size > 1000)
        run("end", "--room", "g", env=self.env)
        wait_for(lambda: not pgid_alive(self.pgid), 15, "window exit after end")

    def emote_fixture(self):
        d = Path(self.env["SWARM_EMOTE_CACHE"])
        # remote emotes are fetched at 2x, so fixtures are 56 px for a 28 px emote
        cat = tiny_image(d / "cat.gif", (255, 0, 255), frames=3, durations=[40, 70, 110], size=56)
        clap = tiny_image(d / "clap.png", (0, 255, 255), size=56)
        from PIL import Image
        hat = Image.new("RGBA", (56, 56))
        hat.paste((255, 255, 0, 255), (0, 0, 56, 16))
        hat.save(d / "hat.png")
        import emotes
        emotes.save_index(d, {"ts": time.time(), "providers": {
            "bttv": {"catJAM": [cat.as_uri(), False], "Clap": [clap.as_uri(), False]},
            "7tv": {"TopHat": [(d / "hat.png").as_uri(), True]}}})

    def shot(self, path):
        # the saved file is cropped to what is drawn, the returned image keeps screen coordinates
        subprocess.run(["import", "-display", self.x.display, "-window", "root", path], timeout=20, check=True)
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGB")
        im.crop(im.convert("L").point(lambda v: v > 0 and 255).getbbox()).save(path)
        return im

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
        self.wait_painted(("key=catJAM", "key=Clap TopHat frames=", "[chat] shown THE_BOSS: ship it catJAM"),
                          10, "emote images loaded and painted")
        a = self.shot(f"{self.root}/a.png")
        magenta = sum(1 for p in a.get_flattened_data() if p[0] > 200 and p[1] < 60)
        cyan = sum(1 for p in a.get_flattened_data() if p[0] < 60 and p[1] > 200 and p[2] > 200)
        yellow = sum(1 for p in a.get_flattened_data() if p[0] > 200 and p[1] > 200 and p[2] < 60)
        self.assertGreater(magenta, 3 * 28 * 28 * 0.8, "three catJAM images")
        self.assertIn("key=catJAM frames=3 size=46x46", self.wlog())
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
        # sample the fixture colours until a different frame appears
        frames = set()
        deadline = time.monotonic() + 4
        for i in range(40):
            im = self.shot(f"{self.root}/frame.png")
            colours = {rgb: count for count, rgb in im.getcolors(im.width * im.height)}
            count, blue = max((colours.get((255, 0, b), 0), b) for b in (255, 59, 119))
            if count > 800:
                frames.add(blue)
            if len(frames) > 1 or time.monotonic() >= deadline:
                break
            time.sleep(0.013 * (i % 5))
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
        self.wait_painted(lambda l: l.count("key=catJAM frames=3 size=46x46") >= 2 and "[chat] zoom size=18" in l,
                          5, "zoom reset painted", after="key=catJAM frames=3 size=46x46")
        self.shot(str(Path(SHOT).with_name("swarm-chatterino.png")))
        self.assertNotIn("Traceback", self.wlog())

    def test_window_icon_is_default_clanker(self):
        from PIL import Image
        self.start()
        wid = window_ids(self.x.display, "swarm: g")[0]
        out = subprocess.run(["xprop", "-id", wid, "-notype", "32c", "_NET_WM_ICON"], capture_output=True, text=True,
                             env=dict(os.environ, DISPLAY=self.x.display), timeout=10).stdout
        self.assertIn("=", out, f"no _NET_WM_ICON on the window: {out!r}")
        vals = [int(v) for v in out.split("=", 1)[1].replace(",", " ").split()]
        want = []
        for px in (72, 36):
            with Image.open(HERE / "badges" / f"clanker-default-{px}.png") as im:
                raw = im.convert("RGBA").tobytes()
            argb = [raw[i + 3] << 24 | raw[i] << 16 | raw[i + 1] << 8 | raw[i + 2] for i in range(0, len(raw), 4)]
            want += [px, px] + argb
        self.assertEqual((len(vals), vals[:2], vals[2 + 72 * 72:4 + 72 * 72]), (len(want), [72, 72], [36, 36]))
        self.assertEqual(vals, want, "icon pixels differ from the clanker-default badge")

    def test_start_installs_entry_for_the_window_class(self):
        # a wayland dock matches the xwayland class to a desktop entry and takes its themed icon
        self.start()
        wid = window_ids(self.x.display, "swarm: g")[0]
        out = subprocess.run(["xprop", "-id", wid, "WM_CLASS"], capture_output=True, text=True,
                             env=dict(os.environ, DISPLAY=self.x.display), timeout=10).stdout
        window_class = out.split("=", 1)[1].split(",")[1].strip().strip('"')
        entry = Path(self.env["XDG_DATA_HOME"], "applications", "swarm-chat.desktop").read_text()
        self.assertIn(f"\nStartupWMClass={window_class}\n", entry)
        self.assertTrue(Path(self.env["XDG_DATA_HOME"], "icons", "hicolor", "72x72", "apps", "swarm-chat.png").exists())

    def test_options_dialog_shares_the_window_class(self):
        # a dialog with its own class gets its own dock tile with a generic icon
        self.start()
        self.focus()
        self.keys("ctrl+comma")
        classes = []
        for wid in (window_ids(self.x.display, "swarm: g")[0], self.options_window()):
            out = subprocess.run(["xprop", "-id", wid, "WM_CLASS"], capture_output=True, text=True,
                                 env=dict(os.environ, DISPLAY=self.x.display), timeout=10).stdout
            classes.append(out.split("=", 1)[1].split(",")[1].strip().strip('"'))
        entry = Path(self.env["XDG_DATA_HOME"], "applications", "swarm-chat.desktop").read_text()
        self.assertEqual(classes[1], classes[0])
        self.assertIn(f"\nStartupWMClass={classes[1]}\n", entry)

    def test_start_survives_unwritable_data_home(self):
        blocker = Path(self.root, "not-a-dir")
        blocker.write_text("")
        self.env["XDG_DATA_HOME"] = str(blocker)
        r = run("start", "--room", "g", env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, rf"\[icon\] failed home={re.escape(str(blocker))} error=\w+")
        wait_for(lambda: window_ids(self.x.display, "swarm: g"), 15, "chat window")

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
        badge_keys = [f"loaded key=badge:{b}" for b in (*colours, *(f"clanker-{v}" for v in ("manager", "pixel", "scout", "default")))]
        self.wait_painted([*badge_keys, f"[chat] badge dropped badge={emotes.JOB_BADGES[one][0]}"],
                          10, "badges loaded and painted")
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
        self.assertIn(f"[chat] badge dropped badge={emotes.JOB_BADGES[one][0]} instances=1", log)
        for v in ("manager", "pixel", "scout", "default"):
            self.assertIn(f"[emotes] loaded key=badge:clanker-{v} frames=1 size={side}x{side}", log)
        self.assertNotIn("badge:clanker-boss", log)

    def test_boss_line_wears_the_chosen_badges(self):
        import emotes
        from PIL import Image
        cache = Path(self.env["SWARM_EMOTE_CACHE"])
        colours = {"broadcaster": (1, 2, 250), "moderator": (3, 250, 4)}
        for badge, colour in colours.items():
            path = emotes.image_path(cache, emotes.badge_source(badge, 26))
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (36, 36), colour + (255,)).save(path, "PNG")
        Path(self.env["SWARM_CONFIG"]).write_text(json.dumps({"boss_badge": "moderator", "boss_clanker": "boss"}))
        self.start()
        self.post("boss", "crown check")
        self.wait_painted(("loaded key=badge:clanker-boss", "loaded key=badge:moderator"), 10, "boss badges loaded")
        im = self.shot(str(Path(SHOT).with_name("swarm-boss-badges.png")))
        side = round(18 * 16 / 11)
        n = sum(1 for p in im.get_flattened_data() if p == colours["moderator"])
        self.assertTrue(0.8 * side * side < n < 1.2 * side * side, f"moderator pixels={n} want ~{side * side}")
        self.assertNotIn(colours["broadcaster"], set(im.get_flattened_data()))
        self.assertNotIn("key=badge:broadcaster", self.wlog())

    def test_boss_line_wears_their_own_png_at_badge_size(self):
        from PIL import Image
        own, colour = Path(self.root, "me.png"), (240, 7, 130)
        Image.new("RGBA", (200, 200), colour + (255,)).save(own)
        Path(self.env["SWARM_CONFIG"]).write_text(json.dumps({"boss_badge": "none", "boss_clanker": "boss",
                                                              "boss_clanker_image": str(own)}))
        self.start()
        self.post("boss", "my own face")
        self.wait_painted(f"loaded key=badge:{own}", 10, "own badge loaded")
        im = self.shot(str(Path(SHOT).with_name("swarm-own-badge.png")))
        side = round(18 * 16 / 11)
        n = sum(1 for p in im.get_flattened_data() if p == colour)
        self.assertTrue(0.8 * side * side < n < 1.2 * side * side, f"own badge pixels={n} want ~{side * side}")
        self.assertLess(max(self.columns(im, lambda p: p == colour)), 140, "own badge should sit before the name")
        self.assertNotIn("badge:clanker-boss", self.wlog())

    def test_badges_centred_on_rows_with_emotes(self):
        import emotes
        from PIL import Image
        self.emote_fixture()
        cache = Path(self.env["SWARM_EMOTE_CACHE"])
        colours = {"broadcaster": (1, 2, 250), "moderator": (3, 250, 4), "artist": (250, 5, 6), "partner": (7, 8, 9)}
        for badge, colour in colours.items():
            Image.new("RGBA", (36, 36), colour + (255,)).save(emotes.image_path(cache, emotes.badge_source(badge, 26)), "PNG")
        self.start()
        self.post("boss", "WHY catJAM")
        self.post("boss", "plain row")
        self.post("manager", "hats on Clap TopHat")
        self.post("pixel", "Clap catJAM")
        self.post("scout", "no emotes here")
        self.post("ada", "a last row so the one above has an edge")
        self.wait_painted(("shown ada: a last row", "key=catJAM", "key=Clap TopHat frames=",
                           *(f"loaded key=badge:{b}" for b in colours)), 10, "emotes and badges loaded")
        im = self.shot(str(Path(SHOT).with_name("swarm-badge-centre.png")))
        px = im.load()
        seen = {}
        for badge, colour in colours.items():
            ys = sorted({y for x in range(200) for y in range(im.height) if px[x, y] == colour})
            runs = [[ys[0]]]
            for y in ys[1:]:
                runs[-1].append(y) if y == runs[-1][-1] + 1 else runs.append([y])
            x0 = min(x for x in range(200) if px[x, runs[0][0]] == colour) - 1
            for run in runs:
                mid, bg = (run[0] + run[-1]) / 2, px[x0, run[0]]
                top = next(y for y in range(run[0], -1, -1) if px[x0, y] != bg) + 1
                bottom = next(y for y in range(run[-1], im.height) if px[x0, y] != bg) - 1
                seen.setdefault(badge, []).append((run[0], run[-1], top, bottom))
                self.assertLessEqual(abs(mid - (top + bottom) / 2), 1.5,
                                     f"{badge} badge y={run[0]}..{run[-1]} not centred in row y={top}..{bottom}")
        self.assertEqual({b: len(r) for b, r in seen.items()},
                         {"broadcaster": 2, "moderator": 1, "artist": 1, "partner": 1}, f"badge rows {seen}")
        self.assertNotIn("Traceback", self.wlog())

    def test_mention_row_only_for_real_mentions(self):
        self.start()
        sent = [("ada", "the boss wants it fast", None, False), ("bix", "@THE_BOSS done", None, True),
                ("cog", "BOSS mode on, bossy and @bosses", None, False), ("dee", "@boss ok", None, True),
                ("eve", "sent the boss.gif", None, False), ("fay", "for you", "boss", True)]
        for who, text, to, _ in sent:
            self.post(who, text, to)
        self.wait_painted("[chat] shown fay:", 10, "last row")
        im = self.shot(str(Path(SHOT).with_name("swarm-mentions.png")))
        px = im.load()
        runs = []
        for y in range(im.height):
            if runs and px[2, y] == runs[-1][0]:
                runs[-1][1] += 1
            else:
                runs.append([px[2, y], 1])
        bands = [c for c, n in runs if n > 10 and c in {(0x19, 0x19, 0x19), (0x4c, 0x2c, 0x31), (0x50, 0x30, 0x35)}]
        got = [c != (0x19, 0x19, 0x19) for c in bands][:len(sent)]
        self.assertEqual(got, [hot for *_, hot in sent], f"row colours {bands}")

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
        wait_for(lambda: self.wlog().count("[chat] ready") == 2, 10, "ready after the touch reload")
        log = self.wlog()
        self.assertIn("[chat] reloaded file=swarmlib.py", log)
        self.assertEqual(log.count("shown ada: before the reload"), 2, "history replayed after reload")
        self.assertEqual(json.loads(Path(self.root, "g", "window.json").read_text()), meta)
        self.assertEqual(chat_pid(meta["pgid"]), pid, "same pid after reload")
        self.assertEqual(log.count("[chat] pin on"), 2, "pin carried over the reload")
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
        wait_for(lambda: self.wlog().count("[chat] ready") == 3, 10, "ready after the fixed reload")
        wid = window_ids(self.x.display, "swarm: g")[0]
        subprocess.run(["xdotool", "key", "--window", wid, "F5"], env=xenv, timeout=10)
        wait_for(lambda: self.wlog().count("[chat] ready") == 4, 10, "ready after F5")
        self.assertIn("[chat] reloaded file=F5", self.wlog())
        self.assertEqual(chat_pid(meta["pgid"]), pid)
        self.assertNotIn("Traceback", self.wlog())

    def test_hot_reload_runs_a_new_setting_read_at_import(self):
        skill = Path(self.root, "skill")
        shutil.copytree(HERE, skill, ignore=shutil.ignore_patterns("__pycache__"))
        r = subprocess.run([str(skill / "swarm"), "start", "--room", "g"], capture_output=True, text=True,
                           env=self.env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        pgid = json.loads(Path(self.root, "g", "window.json").read_text())["pgid"]
        wait_for(lambda: "[chat] ready" in self.wlog(), 15, "first ready")
        pid = chat_pid(pgid)
        conf = skill / "settings.py"
        conf.write_text(conf.read_text().replace(
            "SPEC = {\n", 'SPEC = {\n    "zz_new": (7, "Chat", "A setting added by an update"),\n', 1))
        lib = skill / "swarmlib.py"
        lib.write_text(lib.read_text().replace(
            'BOSS_NAME = settings.load()["boss_name"]\n',
            'BOSS_NAME = settings.load()["boss_name"]\nZZ_NEW = settings.load()["zz_new"]\n', 1))
        wait_for(lambda: "[chat] reloaded" in self.wlog() or "reload refused" in self.wlog(), 15, "reload outcome")
        log = self.wlog()
        self.assertNotIn("reload refused", log)
        self.assertIn("[chat] reloaded", log)
        self.assertEqual(chat_pid(pgid), pid, "same pid after reload")
        self.assertNotIn("Traceback", log)

    def reload_by_f5(self, n):
        wid = window_ids(self.x.display, "swarm: g")[0]
        subprocess.run(["xdotool", "key", "--window", wid, "F5"], env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
        self.await_ready(n, f"ready number {n} after F5")

    def await_ready(self, n, what):
        # keys follow the ready line at once, so a ready logged before the input holds focus loses them
        wait_for(lambda: self.wlog().count("[chat] ready") == n, 10, what, every=0.002)

    def ready_focus(self):
        return re.findall(r"\[chat\] ready .*focus=(\w+)", self.wlog())[-1]

    def test_reload_keeps_the_x_window(self):
        # a new x window would land on whichever monitor holds the mouse
        self.start()
        self.post("ada", "before the reload")
        wait_for(lambda: "[chat] ready" in self.wlog(), 10, "ready")
        before = window_ids(self.x.display, "swarm: g")
        subprocess.run(["xdotool", "key", "--window", before[0], "ctrl+plus"], env=dict(os.environ, DISPLAY=self.x.display),
                       timeout=10)
        wait_for(lambda: "[chat] zoom size=" in self.wlog(), 5, "zoom in")
        zoomed = re.findall(r"\[chat\] zoom size=(\d+)", self.wlog())[-1]
        self.reload_by_f5(2)
        self.assertEqual(re.findall(r"\[chat\] start room=g font=.* size=(\d+)", self.wlog())[-1], zoomed, "zoom kept")
        self.assertIn("[chat] reloaded file=F5", self.wlog())
        self.assertEqual(window_ids(self.x.display, "swarm: g"), before, "same x window after reload")
        self.assertEqual(self.wlog().count("shown ada: before the reload"), 2, "history replayed after reload")
        self.assertNotIn("Traceback", self.wlog())

    def test_reload_ready_without_keyboard_focus(self):
        # f5 needs focus, so a source edit drives this reload
        skill = Path(self.root, "skill")
        shutil.copytree(HERE, skill, ignore=shutil.ignore_patterns("__pycache__", ".git", "build", "dist"))
        subprocess.run([str(skill / "swarm"), "start", "--room", "g", "--wait-ready"],
                       env=self.env, check=True, timeout=25, capture_output=True)
        self.move(1000, 760)
        source = skill / "emotes.py"
        source.write_text(source.read_text() + "\n")
        wait_for(lambda: self.wlog().count("[chat] ready") == 2, 10, "ready after the reload")
        self.assertIn("[chat] reloaded file=emotes.py", self.wlog())
        self.assertEqual(self.ready_focus(), "none")

    def test_bundled_refresh_ignores_adjacent_source(self):
        skill = Path(self.root, "skill")
        shutil.copytree(HERE, skill, ignore=shutil.ignore_patterns("__pycache__", ".git", "build", "dist"))
        source = skill / "chat.py"
        source.write_bytes(source.read_bytes().replace(b"import sys\n", b"import sys\nsys.frozen = True\n"))
        subprocess.run([str(skill / "swarm"), "start", "--room", "g", "--wait-ready"],
                       env=self.env, check=True, timeout=25, capture_output=True)
        source.write_text("raise RuntimeError('adjacent source ran')")
        self.focus()
        self.type("draft")
        self.reload_by_f5(2)
        self.sent("draft", 1)
        self.assertEqual(self.ready_focus(), "input", "keys typed after ready reach the input")
        self.assertNotIn("adjacent source ran", self.wlog())

    def test_reload_recovers_failed_build_with_draft(self):
        skill = Path(self.root, "skill")
        shutil.copytree(HERE, skill, ignore=shutil.ignore_patterns("__pycache__", ".git", "build", "dist"))
        subprocess.run([str(skill / "swarm"), "start", "--room", "g", "--wait-ready"],
                       env=self.env, check=True, timeout=25, capture_output=True)
        before = window_ids(self.x.display, "swarm: g")
        self.focus()
        self.type("ac")
        self.keys("Left")
        source = skill / "chat.py"
        good = source.read_text()
        source.write_text(good.replace("self.build_input(root)", 'self.build_input(root)\n        raise RuntimeError("bad build")'))
        wait_for(lambda: "bad build" in self.wlog(), 10, "broken build detected")
        self.await_ready(2, "previous build restored")
        self.type("b")
        self.assertEqual(window_ids(self.x.display, "swarm: g"), before)
        self.assertEqual(self.ready_focus(), "input", "restored build takes keys")
        source.write_text(good)
        self.await_ready(3, "fixed build loaded")
        self.assertEqual(self.ready_focus(), "input", "fixed build takes keys")
        self.sent("abc", 1)
        self.assertNotIn("Traceback", self.wlog())

    def test_reload_drops_removed_key_bindings(self):
        skill = Path(self.root, "skill")
        shutil.copytree(HERE, skill, ignore=shutil.ignore_patterns("__pycache__"))
        r = subprocess.run([str(skill / "swarm"), "start", "--room", "g"], capture_output=True, text=True, env=self.env,
                           timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        wait_for(lambda: "[chat] ready" in self.wlog(), 15, "ready")
        src = (skill / "chat.py").read_text()
        line = '        self.hook("<Control-comma>", lambda _e: self.options())\n'
        self.assertEqual(src.count(line), 1)
        (skill / "chat.py").write_text(src.replace(line, ""))
        wait_for(lambda: self.wlog().count("[chat] ready") == 2, 10, "ready after the edit reload")
        wid = window_ids(self.x.display, "swarm: g")[0]
        subprocess.run(["xdotool", "key", "--window", wid, "ctrl+comma"], env=dict(os.environ, DISPLAY=self.x.display),
                       timeout=10)
        time.sleep(0.15)
        self.assertNotIn("[chat] options open", self.wlog())
        self.assertNotIn("Traceback", self.wlog())

    def test_badges_survive_a_reload(self):
        # the old chat's images are collected on reload and must not take the new ones with them
        import emotes
        from PIL import Image
        blue = (1, 2, 250)
        cache = Path(self.env["SWARM_EMOTE_CACHE"])
        Image.new("RGBA", (36, 36), blue + (255,)).save(emotes.image_path(cache, emotes.badge_source("broadcaster", 26)), "PNG")
        self.start()
        self.post("boss", "badge row")
        wait_for(lambda: "loaded key=badge:broadcaster" in self.wlog(), 10, "badge loaded")
        self.reload_by_f5(2)
        self.wait_painted(lambda l: l.count("loaded key=badge:broadcaster") == 2, 10,
                          "badge loaded after reload", after="loaded key=badge:broadcaster")
        im = self.shot(str(Path(SHOT).with_name("swarm-badge-reload.png")))
        self.assertTrue(self.columns(im, lambda p: p == blue), "badge gone after the reload")
        self.assertNotIn("Traceback", self.wlog())

    def test_reload_frees_the_old_chat(self):
        self.start()
        wait_for(lambda: "[chat] ready" in self.wlog(), 10, "ready")
        for n in (2, 3):
            self.reload_by_f5(n)
            wait_for(lambda: self.wlog().count("[chat] reload freed=") == n - 1, 5, "freed line")
        self.assertEqual(re.findall(r"\[chat\] reload freed=(\w+)", self.wlog()), ["yes", "yes"])

    def test_reload_keeps_the_max_hours_deadline(self):
        t0 = time.monotonic()
        self.start("--max-hours", "0.0025")
        wait_for(lambda: "[chat] ready" in self.wlog(), 10, "ready")
        time.sleep(max(0, t0 + 5 - time.monotonic()))
        self.reload_by_f5(2)
        wait_for(lambda: not pgid_alive(self.pgid), t0 + 9 + 3 - time.monotonic(), "exit at the first deadline")

    def test_reloads_do_not_pile_up_threads(self):
        self.start()
        wait_for(lambda: "[chat] ready" in self.wlog(), 10, "ready")
        pid = chat_pid(self.pgid)
        tasks = len(os.listdir(f"/proc/{pid}/task"))
        for n in (2, 3, 4):
            self.reload_by_f5(n)
        counts = [int(t) for t in re.findall(r"\[chat\] reloaded file=F5 pid=\d+ mode=inplace threads=(\d+)", self.wlog())]
        self.assertEqual(len(counts), 3, self.wlog()[-2000:])
        self.assertLessEqual(counts[-1], counts[0], f"threads per reload {counts}")
        wait_for(lambda: len(os.listdir(f"/proc/{pid}/task")) <= tasks + 1, 3, "old reload threads exit")
        self.assertEqual(chat_pid(self.pgid), pid)
        self.assertLessEqual(len(os.listdir(f"/proc/{pid}/task")), tasks + 1, "os threads after 3 reloads")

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
        self.wait_painted(("[chat] image missing path=", "[chat] image shown path=", "[chat] shown ada: after the images"),
                          10, "image and missing image painted")
        im = self.shot(str(Path(SHOT).with_name("swarm-images.png")))
        px = im.load()
        green = [(x, y) for x in range(im.width) for y in range(im.height) if px[x, y] == (10, 200, 30)]
        xs, ys = [p[0] for p in green], [p[1] for p in green]
        self.assertEqual((max(xs) - min(xs) + 1, max(ys) - min(ys) + 1), (400, 300), "fit in 420x300 keeping aspect")
        self.assertGreater(len(green), 400 * 300 * 0.98)
        self.assertIn(f"[chat] image missing path={self.root}/gone.png", self.wlog())
        self.assertIn("[chat] shown pixel: the new look", self.wlog())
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
        wait_for(lambda: (rows := self.green_rows(f"{self.root}/s.png")) and min(rows) > before, 3, "wheel up moved view")
        after = self.green_rows(f"{self.root}/s.png")
        self.assertTrue(after and min(after) > before, f"wheel up over the image moves it down: {before} -> {after[:1]}")
        swarmlib.post("g", "ada", "new line while scrolled up")
        self.wait_painted("shown ada: new line while scrolled up", 5, "scrolled line painted")
        self.assertEqual(min(self.green_rows(f"{self.root}/s.png")), min(after), "scrolled up stays put")
        subprocess.run(["xdotool", "click", "--repeat", "30", "--delay", "20", "5"], env=xenv, timeout=20)
        for i in range(10):
            swarmlib.post("g", "ada", f"more filler {i}")
        swarmlib.post("g", "pixel", "second image", image=str(big))
        wait_for(lambda: self.wlog().count("[chat] image shown") >= 2, 10, "second thumbnail")
        wait_for(self.image_fully_visible, 3, "back at bottom, following again")
        subprocess.run(["xdotool", "click", "1", "key", "--delay", "50", "Prior", "Prior"], env=xenv, timeout=10)
        wait_for(lambda: not self.image_fully_visible(), 3, "page up moved the view")
        swarmlib.post("g", "ada", "posted while paged up")
        self.wait_painted("shown ada: posted while paged up", 5, "paged up line painted")
        self.assertFalse(self.image_fully_visible(), "paged up stays put")
        subprocess.run(["xdotool", "key", "--delay", "50", "Next", "Next", "Next", "Next", "Next"], env=xenv, timeout=10)
        wait_for(self.image_fully_visible, 3, "page down back to the bottom")
        bump = time.time() + 5
        os.utime(skill / "swarmlib.py", (bump, bump))
        wait_for(lambda: self.wlog().count("[chat] ready") == 2, 10, "ready after reload")
        wait_for(lambda: self.wlog().count("[chat] image shown") >= 4, 10, "thumbnails after reload")
        wait_for(self.image_fully_visible, 3, "bottom after reload")
        self.assertNotIn("Traceback", self.wlog())

    def test_gif_posts_animate(self):
        from PIL import Image
        colours = [(200, 10, 10), (10, 10, 200), (200, 200, 10)]
        gif = Path(self.root, "anim.gif")
        imgs = [Image.new("RGB", (800, 600), c) for c in colours]
        imgs[0].save(gif, save_all=True, append_images=imgs[1:], duration=[90, 90, 90], loop=0)
        webp = Path(self.root, "anim.webp")
        imgs = [Image.new("RGBA", (200, 100), c + (255,)) for c in ((90, 0, 90), (0, 90, 90))]
        imgs[0].save(webp, save_all=True, append_images=imgs[1:], duration=[60, 60], loop=0, lossless=True)
        opened = Path(self.root, "opened.txt")
        opener = Path(self.root, "fake-open")
        opener.write_text(f"#!/bin/sh\nprintf '%s' \"$1\" > {opened}\n")
        opener.chmod(0o755)
        self.env["SWARM_OPEN"] = str(opener)
        self.start()
        swarmlib.post("g", "pixel", "it moves", image=str(gif))
        swarmlib.post("g", "spray", "", image=str(webp))
        wait_for(lambda: self.wlog().count("[chat] image shown") >= 2, 10, "both thumbnails")
        self.assertIn(f"[chat] image shown path={gif} size=400x300 frames=3", self.wlog())
        self.assertIn(f"[chat] image shown path={webp} size=200x100 frames=2", self.wlog())
        seen, webps = set(), set()
        for i in range(8):
            im = self.shot(f"{self.root}/g{i}.png")
            px = im.load()
            grid = [px[x, y] for x in range(0, im.width, 4) for y in range(0, im.height, 4)]
            seen |= {c for c in colours if grid.count(c) > 400 * 300 / 16 * 0.9}
            webps |= {c for c in ((90, 0, 90), (0, 90, 90)) if grid.count(c) > 200 * 100 / 16 * 0.9}
            time.sleep(0.07)
        self.assertGreaterEqual(len(seen), 2, f"gif frames should cycle, saw {seen}")
        self.assertEqual(len(webps), 2, f"webp frames should cycle, saw {webps}")
        px = im.load()
        pts = [(x, y) for x in range(im.width) for y in range(im.height) if px[x, y] in colours]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.assertEqual((max(xs) - min(xs) + 1, max(ys) - min(ys) + 1), (400, 300), "frame fits 420x300")
        self.assertEqual(len(pts), 400 * 300, "one whole frame")
        cx, cy = (min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2
        xenv = dict(os.environ, DISPLAY=self.x.display)
        subprocess.run(["xdotool", "mousemove", "--sync", str(cx), str(cy), "click", "1"], env=xenv, timeout=10)
        wait_for(lambda: opened.exists() and opened.read_text() == str(gif), 5, "click opens the gif")
        self.assertNotIn("Traceback", self.wlog())

    def qx_fixture(self, n):
        # codes no twitch global contains, so nothing here reaches the network
        d = Path(self.env["SWARM_EMOTE_CACHE"])
        self.env["https_proxy"] = self.env["http_proxy"] = "http://127.0.0.1:9"
        cat = tiny_image(d / "qxcat.gif", (255, 0, 255), frames=3, durations=[40, 70, 110], size=56)
        clap = tiny_image(d / "qxclap.png", (0, 255, 255), size=56)
        b = tiny_image(d / "aqxb.png", (255, 255, 0), size=56)
        grey = tiny_image(d / "grey.png", (90, 90, 90), size=56)
        bttv = {"qxCat": [cat.as_uri(), False], "QXclap": [clap.as_uri(), False], "aqxB": [b.as_uri(), False]}
        bttv.update({f"qxN{i:02}": [grey.as_uri(), False] for i in range(n)})
        import emotes
        emotes.save_index(d, {"ts": time.time(), "providers": {"bttv": bttv}})

    def keys(self, *keys):
        subprocess.run(["xdotool", "key", "--delay", "4", *keys], env=dict(os.environ, DISPLAY=self.x.display),
                       timeout=20)
        time.sleep(0.03)

    def type(self, text):
        subprocess.run(["xdotool", "type", "--delay", "4", text], env=dict(os.environ, DISPLAY=self.x.display),
                       timeout=20)
        time.sleep(0.03)

    def focus(self):
        wid = window_ids(self.x.display, "swarm: g")[0]
        subprocess.run(["xdotool", "windowfocus", "--sync", wid], env=dict(os.environ, DISPLAY=self.x.display),
                       timeout=10)

    def boss_texts(self):
        log = Path(self.root, "g", "chat.jsonl")
        return [m["text"] for m in map(json.loads, log.read_text().splitlines()) if m["from"] == "boss"]

    def sent(self, text, n):
        self.keys("Return")
        wait_for(lambda: len(self.boss_texts()) >= n, 5, f"boss message {n}: {text!r}")
        self.assertEqual(self.boss_texts()[n - 1], text)

    def test_tab_completes_emotes_and_names(self):
        self.qx_fixture(0)
        Path(self.env["SWARM_CONFIG"]).write_text(json.dumps({"at_popup": False, "emote_popup": False}))
        self.start()
        for who in ("ada", "bix", "bob"):
            self.post(who, f"{who} checking in")
        wait_for(lambda: "shown bob: bob checking in" in self.wlog(), 5, "senders shown")
        self.focus()
        self.type("qx")
        self.keys("Tab", "Tab", "Tab", "shift+Tab")
        self.type("hi")
        self.sent("QXclap hi", 1)
        self.type("QXC")
        self.keys("Tab")
        self.type("ok")
        self.sent("qxCat ok", 2)
        self.type("qx")
        self.keys("shift+Tab")
        self.sent("QXclap", 3)
        self.type("yo @B")
        self.keys("Tab", "Tab")
        self.type("go")
        self.sent("yo @bob go", 4)
        self.type("@a")
        self.keys("Tab")
        self.type("qx")
        self.keys("Tab")
        self.sent("@ada qxCat", 5)
        self.keys("Tab")
        self.type("nothing")
        self.keys("Tab")
        self.type("!")
        self.sent("nothing!", 6)
        self.type(":qx @a")
        self.keys("Tab")
        self.sent(":qx @ada", 7)
        self.assertNotIn("[chat] popup", self.wlog())
        self.assertNotIn("Traceback", self.wlog())

    def test_at_popup(self):
        self.start()
        for who in ("ada", "bix", "bob", "otter", "scout"):
            self.post(who, f"{who} checking in")
        self.post("bix", "and again")
        self.wait_painted(("shown bix: and again", "loaded key=badge:clanker-otter", "loaded key=badge:clanker-default"),
                          10, "senders and badges")
        self.focus()
        self.type("hey @")
        wait_for(lambda: "[chat] popup query=@ shown=5 top=@bix,@scout,@otter" in self.wlog(), 5, "popup for a bare @")
        time.sleep(0.05)
        im = self.window_shot(window_ids(self.x.display, "swarm: g")[0], "swarm-at-popup.png")
        self.assertEqual(im.size, (720, 680), "shot cropped to the window")
        px = im.load()
        box = lambda f: [(x, y) for x in range(im.width) for y in range(im.height) if f(px[x, y])]
        px = im.load()
        entry = [y for y in range(im.height) if px[100, y] == (0x24, 0x24, 0x24)]
        picked = [y for y in range(im.height) if px[400, y] == (0x3a, 0x3a, 0x3a)]
        self.assertTrue(entry and picked and max(picked) < min(entry), "picked row above the input box")
        teal = [p for p in box(lambda c: c == (0, 163, 163)) if min(picked) <= p[1] <= max(picked)]
        self.assertGreater(len(teal), 100, "the picked row shows the clanker badge")
        turbo = [p for p in box(lambda c: c == (120, 120, 120)) if max(picked) < p[1] < min(entry)]
        self.assertGreater(len(turbo), 300, "otter's row shows its job badge")
        self.keys("BackSpace")
        self.type("@o")
        wait_for(lambda: "[chat] popup query=@o shown=3 top=@otter,@scout,@bob" in self.wlog(), 5, "closest name first")
        self.keys("BackSpace", "BackSpace")
        self.type("@b")
        wait_for(lambda: "[chat] popup query=@b shown=2 top=@bix,@bob" in self.wlog(), 5, "filtered to b")
        self.type("o")
        wait_for(lambda: "[chat] popup query=@bo shown=1 top=@bob" in self.wlog(), 5, "filtered to bo")
        self.keys("Return")
        wait_for(lambda: "[chat] popup closed" in self.wlog(), 5, "popup closed")
        self.type("hi")
        self.sent("hey @bob hi", 1)
        self.type("@t")
        wait_for(lambda: "[chat] popup query=@t shown=2 top=@scout,@otter" in self.wlog(), 5, "substring match")
        self.keys("Tab")
        n = self.wlog().count("[chat] popup query=@ shown=5")
        self.type("and @")
        wait_for(lambda: self.wlog().count("[chat] popup query=@ shown=5") == n + 1, 5, "bare @ again")
        self.keys("Down", "Down", "Return")
        self.sent("@scout and @otter", 2)
        self.type("@a")
        wait_for(lambda: "[chat] popup query=@a " in self.wlog(), 5, "popup for @a")
        self.keys("Escape")
        self.type("x")
        self.sent("@ax", 3)
        self.assertNotIn("Traceback", self.wlog())

    def test_at_popup_off_keeps_tab(self):
        Path(self.env["SWARM_CONFIG"]).write_text(json.dumps({"at_popup": False}))
        self.start()
        for who in ("ada", "bix", "bob"):
            self.post(who, f"{who} checking in")
        wait_for(lambda: "shown bob: bob checking in" in self.wlog(), 5, "senders shown")
        self.focus()
        self.type("@")
        time.sleep(0.15)
        self.type("b")
        time.sleep(0.15)
        self.assertNotIn("[chat] popup", self.wlog())
        self.keys("Tab")
        self.type("hi")
        self.sent("@bix hi", 1)
        self.assertNotIn("[chat] popup", self.wlog())

    def options_window(self):
        wait_for(lambda: window_ids(self.x.display, "swarm options"), 5, "options window")
        return window_ids(self.x.display, "swarm options")[0]

    def size(self, wid):
        geo = subprocess.run(["xdotool", "getwindowgeometry", "--shell", wid], capture_output=True, text=True,
                             env=dict(os.environ, DISPLAY=self.x.display), timeout=10).stdout
        g = dict(line.split("=") for line in geo.split())
        return int(g["WIDTH"]), int(g["HEIGHT"])

    def click(self, wid, x, y):
        w, h = self.size(wid)
        subprocess.run(["xdotool", "mousemove", "--window", wid, str(x % w), str(y % h), "click", "1"],
                       env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
        time.sleep(0.05)

    def window_shot(self, wid, name):
        path = str(Path(SHOT).with_name(name))
        subprocess.run(["import", "-display", self.x.display, "-window", wid, path], timeout=20, check=True)
        from PIL import Image
        with Image.open(path) as im:
            return im.convert("RGB")

    def runs(self, im, y, colour):
        px, out, start = im.load(), [], None
        for x in range(im.width + 1):
            hit = x < im.width and px[x, y] == colour
            if hit and start is None:
                start = x
            elif not hit and start is not None:
                out.append(x - start)
                start = None
        return out

    def test_update_button_installs_release_and_reloads(self):
        skill = install_skill(Path(self.root, "skill"), "0.5.0")
        self.env["SWARM_UPDATE_URL"] = serve_release(self, Path(self.root), "0.6.0")
        Path(self.env["SWARM_CONFIG"]).write_text(json.dumps({"chat_delay": False}))
        r = subprocess.run([sys.executable, str(skill / "swarm"), "start", "--room", "g"], capture_output=True,
                           text=True, env=self.env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.pgid = json.loads(Path(self.root, "g", "window.json").read_text())["pgid"]
        wait_for(lambda: "[chat] update available version=0.6.0 current=0.5.0" in self.wlog(), 20, "update offer")
        main = window_ids(self.x.display, "swarm: g")[0]
        green = (0x2e, 0x7d, 0x32)

        def button():
            bar = self.window_shot(main, "swarm-update.png")
            return [(x, y) for x in range(bar.width) for y in range(bar.height - 45, bar.height)
                    if bar.getpixel((x, y)) == green]
        wait_for(button, 5, "green update button")
        hits = button()
        self.assertGreater(len(hits), 150, "a green update button in the input bar")
        xs, ys = [p[0] for p in hits], [p[1] for p in hits]
        self.click(main, (min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2)
        wait_for(lambda: "[chat] update installed version=0.6.0" in self.wlog(), 20, "installed update")
        wait_for(lambda: "reloaded file=update" in self.wlog(), 10, "reload after update")
        wait_for(lambda: self.wlog().count("[chat] ready") >= 2, 10, "ready after update reload")
        self.assertEqual((skill / "VERSION").read_text(), "0.6.0\n")
        self.assertEqual((skill / "SKILL.md").read_text(), "new 0.6.0")
        self.assertEqual(button(), [], "no update button once current")

    def test_options_dialog(self):
        self.qx_fixture(0)
        self.start(instant=False)
        self.post("ada", "hello")
        wait_for(lambda: "[chat] ready" in self.wlog(), 10, "ready")
        pid = chat_pid(self.pgid)
        cfg = Path(self.env["SWARM_CONFIG"])
        main = window_ids(self.x.display, "swarm: g")[0]
        bar = self.window_shot(main, "swarm-bar.png")
        gear = [(x, y) for x in range(620, 680) for y in range(640, 670) if bar.getpixel((x, y)) == (0x8c, 0x7f, 0x7f)]
        self.assertGreater(len(gear), 60, "a solid gear left of pin")
        xs, ys = [p[0] for p in gear], [p[1] for p in gear]
        self.click(main, (min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2)
        wait_for(lambda: "[chat] options open" in self.wlog(), 5, "options opened by the gear")
        opts = self.options_window()
        wait_for(lambda: self.size(opts)[0] > 100, 5, "options window sized")
        time.sleep(0.05)
        im = self.window_shot(opts, "swarm-options-images.png")
        self.assertEqual(im.size, self.size(opts), "shot cropped to the dialog")
        buttons = self.runs(im, im.height - 13, (0x24, 0x24, 0x24))
        self.assertEqual(len(buttons), 4, buttons)
        self.assertEqual(len(set(buttons[1:])), 1, f"OK, Cancel and Apply share a width {buttons}")
        self.keys("Escape")
        wait_for(lambda: not window_ids(self.x.display, "swarm options"), 5, "Esc cancels")
        self.focus()
        self.type("half typed")
        self.keys("ctrl+comma")
        wait_for(lambda: self.wlog().count("[chat] options open") == 2, 5, "options opened by Ctrl+comma in the entry")
        opts = self.options_window()
        self.focus()
        self.keys("ctrl+comma")
        wait_for(lambda: "[chat] options raised" in self.wlog(), 5, "a second Ctrl+comma raises the open dialog")
        self.assertEqual(window_ids(self.x.display, "swarm options"), [opts])
        self.keys("Down")
        wait_for(lambda: "[chat] options page=Mentions" in self.wlog(), 5, "Mentions page")
        self.keys("Tab", "space")
        self.assertFalse(cfg.exists(), "nothing written before Apply")
        self.click(opts, -50, -22)
        wait_for(lambda: cfg.exists(), 5, "Apply writes the config")
        self.assertIs(json.loads(cfg.read_text())["mention_hover"], False)
        self.assertIn(f"[chat] options saved keys=mention_hover path={cfg}", self.wlog())
        self.click(opts, 40, 93)
        wait_for(lambda: "[chat] options page=Agents" in self.wlog(), 5, "Agents page by click")
        time.sleep(0.05)
        self.window_shot(opts, "swarm-options-agents.png")
        self.keys("Tab", "Up")
        self.click(opts, -50, -22)
        wait_for(lambda: json.loads(cfg.read_text())["emote_every"] == 4, 5, "spinbox steps up by one")
        # past the banter switch and its rate to the temperature
        self.keys("Tab", "Tab", "Tab", "Up")
        self.click(opts, -50, -22)
        wait_for(lambda: json.loads(cfg.read_text())["temperature"] == 0.6, 5, "temperature steps by 0.1")
        self.click(opts, 40, 55)
        wait_for(lambda: "[chat] options page=Emotes" in self.wlog(), 5, "Emotes page by click")
        self.keys("Tab", "space")
        self.click(opts, -150, -22)
        wait_for(lambda: not window_ids(self.x.display, "swarm options"), 5, "Cancel closes")
        self.assertIs(json.loads(cfg.read_text())["emote_popup"], True, "Cancel writes nothing")
        self.focus()
        self.keys("ctrl+comma")
        opts = self.options_window()
        def focused():
            result = subprocess.run(["xdotool", "getwindowfocus"], env=self.env, capture_output=True,
                                    text=True, timeout=5)
            return result.stdout.strip() == opts
        wait_for(focused, 5, "options list focused")
        self.keys("Down")
        wait_for(lambda: self.wlog().count("[chat] options page=Mentions") == 2, 5, "Mentions page again")
        self.click(opts, 110, -22)
        self.click(opts, -50, -22)
        wait_for(lambda: json.loads(cfg.read_text())["mention_hover"] is True, 5, "reset to defaults applied")
        self.assertIn("[chat] options saved keys=mention_hover", self.wlog().split("options page=Mentions")[-1])
        self.keys("Down", "Tab", "space", "Return")
        wait_for(lambda: self.wlog().count("[chat] ready") == 2, 10, "ready after OK reloads")
        self.assertIn("[chat] reloaded file=options", self.wlog())
        self.assertIs(json.loads(cfg.read_text())["emote_popup"], False, "OK applies")
        self.assertEqual(chat_pid(self.pgid), pid, "same pid after the reload")
        self.focus()
        self.type(":qx")
        time.sleep(0.15)
        self.assertNotIn("[chat] popup", self.wlog())
        self.assertNotIn("Traceback", self.wlog())

    def popup_shot(self, name):
        im = self.shot(str(Path(SHOT).with_name(name)))
        px = im.load()
        box = lambda f: [(x, y) for x in range(im.width) for y in range(im.height) if f(px[x, y])]
        return im, box

    def test_colon_popup(self):
        self.qx_fixture(40)
        self.start()
        self.focus()
        xenv = dict(os.environ, DISPLAY=self.x.display)
        subprocess.run(["xdotool", "mousemove", "--sync", "1000", "760"], env=xenv, timeout=10)
        self.type(":q")
        time.sleep(0.15)
        self.assertNotIn("[chat] popup", self.wlog())
        self.type("x")
        wait_for(lambda: "[chat] popup query=qx shown=30 top=qxCat,QXclap,qxN00" in self.wlog(), 5, "popup for :qx")
        self.wait_painted("[emotes] loaded key=pop:qxCat frames=3 size=47x47", 10, "big popup emote")
        im, box = self.popup_shot("swarm-popup.png")
        cat, clap = box(MAGENTA), box(CYAN)
        xs, ys = [p[0] for p in cat], [p[1] for p in cat]
        self.assertEqual((max(xs) - min(xs) + 1, max(ys) - min(ys) + 1), (47, 47), "qxCat at 32 px times zoom")
        self.assertTrue(clap and min(p[1] for p in clap) > max(ys), "QXclap row under qxCat")
        px = im.load()
        entry = [y for y in range(im.height) if px[100, y] == (0x24, 0x24, 0x24)]
        self.assertTrue(entry and max(p[1] for p in clap) < min(entry), "popup sits above the input box")
        self.assertEqual(px[max(xs) + 200, min(ys) + 20], (0x3a, 0x3a, 0x3a), "first row selected")
        self.assertIn((0x91, 0x46, 0xff), {px[x, min(ys) + 20] for x in range(min(xs))}, "accent bar on the pick")
        self.assertNotIn((0x91, 0x46, 0xff), {px[x, min(clap)[1] + 20] for x in range(min(xs))}, "one accent bar")
        thumb = [x for x in range(max(xs) + 400, 700) for y in range(min(ys), min(entry)) if px[x, y] == (0x57, 0x57, 0x57)]
        self.assertGreater(len(thumb), 200, "scrollbar shows 30 rows do not fit")
        rows = [px[max(xs) + 200, min(p[1] for p in clap) + k * (min(p[1] for p in clap) - min(ys)) + 20] for k in range(3)]
        self.assertEqual(set(rows), {(0x19, 0x19, 0x19), (0x22, 0x22, 0x22)}, f"rows alternate {rows}")
        self.assertEqual(rows[0], rows[2], f"rows alternate {rows}")
        y = min(p[1] for p in clap) + (min(p[1] for p in clap) - min(ys)) + 20
        subprocess.run(["xdotool", "mousemove", "--sync", str(max(xs) + 300), str(y)], env=xenv, timeout=10)
        time.sleep(0.05)
        im, _ = self.popup_shot("swarm-popup-hover.png")
        self.assertEqual(im.load()[max(xs) + 200, y], (0x2e, 0x2e, 0x2e), "hover lights the row under the mouse")
        subprocess.run(["xdotool", "mousemove", "--sync", "1000", "760"], env=xenv, timeout=10)
        self.keys("Down", "Return")
        wait_for(lambda: "[chat] popup closed" in self.wlog(), 5, "popup closed")
        self.type("go")
        self.sent("QXclap go", 1)
        self.type("hey :qxb")
        wait_for(lambda: "[chat] popup query=qxb shown=1 top=aqxB" in self.wlog(), 5, "substring match")
        self.keys("Tab")
        self.type(":qx")
        wait_for(lambda: self.wlog().count("[chat] popup query=qx ") == 3, 5, "popup again")
        self.keys("Escape")
        wait_for(lambda: self.wlog().count("[chat] popup closed") >= 2, 5, "Esc closes popup")
        time.sleep(0.05)
        _, box = self.popup_shot("swarm-popup-esc.png")
        self.assertEqual(box(MAGENTA), [], "Esc hides the popup")
        self.keys("BackSpace", "BackSpace", "BackSpace")
        self.sent("hey aqxB", 2)
        self.type(":qxzz")
        wait_for(lambda: self.wlog().count("[chat] popup closed") == 4, 5, "popup closed on miss")
        self.keys(*["BackSpace"] * 5)
        n = self.wlog().count("[chat] popup query=qx ")
        self.type(":qx")
        wait_for(lambda: self.wlog().count("[chat] popup query=qx ") == n + 1, 5, "popup for the mouse")
        self.keys("ctrl+plus")
        self.wait_painted("[emotes] loaded key=pop:qxCat frames=3 size=49x49", 10, "popup follows zoom")
        _, box = self.popup_shot("swarm-popup-zoom.png")
        clap = box(CYAN)
        self.assertTrue(clap, "QXclap visible after zoom")
        clap = [p for p in clap if p[1] > max(q[1] for q in clap) - 60]
        cx, cy = sum(p[0] for p in clap) // len(clap), sum(p[1] for p in clap) // len(clap)
        subprocess.run(["xdotool", "mousemove", "--sync", str(cx + 150), str(cy), "click", "1"],
                       env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
        wait_for(lambda: self.wlog().count("[chat] popup closed") >= 5, 5, "click closes popup")
        self.type("x")
        self.sent("QXclap x", 3)
        self.assertNotIn("Traceback", self.wlog())

    def clipboard(self, want=None):
        code = "import tkinter as tk; r = tk.Tk(); r.withdraw(); print(r.clipboard_get(), end='')"
        def read():
            r = subprocess.run([sys.executable, "-c", code], env=dict(self.env, DISPLAY=self.x.display),
                               capture_output=True, text=True, timeout=10)
            return r.stdout
        if want is None:
            return read()
        wait_for(lambda: want in read(), 2, f"clipboard {want!r}")
        return read()

    def vivid(self, im):
        return sum(1 for _, sat, val in im.convert("HSV").get_flattened_data() if sat > 120 and val > 120)

    def test_emoji_show_as_colour_images(self):
        cfg = Path(self.env["SWARM_CONFIG"])
        cfg.write_text(json.dumps({"emoji_images": False}))
        self.start()
        self.post("ada", "ship \U0001F600 it")
        self.wait_painted("shown ada:", 5, "message painted")
        off = self.vivid(self.shot(f"{self.root}/off.png"))
        self.assertNotIn("key=emoji:", self.wlog())
        run("stop", "--room", "g", env=self.env)
        wait_for(lambda: not pgid_alive(self.pgid), 15, "window exit")
        cfg.write_text(json.dumps({"emoji_images": True}))
        self.start()
        self.wait_painted("loaded key=emoji:\U0001F600 frames=1", 10, "emoji image")
        on = self.vivid(self.shot(f"{self.root}/on.png"))
        self.assertGreater(on - off, 28 * 28 // 4, f"colour pixels off={off} on={on}")
        self.focus()
        subprocess.run(["xdotool", "mousemove", "--sync", "5", "20", "mousedown", "1", "mousemove", "--sync", "690",
                        "20", "mouseup", "1"], env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
        time.sleep(0.05)
        self.keys("ctrl+c")
        self.assertIn("ada: ship \U0001F600 it", self.clipboard("ada: ship \U0001F600 it"))
        self.assertNotIn("Traceback", self.wlog())

    def test_emoji_track_the_text_line(self):
        self.emote_fixture()
        self.start("--font-size", "16")
        self.post("ada", "ship \U0001F600 Clap it")
        wait_for(lambda: "[chat] start" in self.wlog(), 10, "start line")
        line = re.search(r"\[chat\] start .* line=(\d+)", self.wlog())[1]
        self.wait_painted(lambda l: bool(re.search(rf"loaded key=emoji:\U0001F600 frames=1 size=\d+x{line}\b", l)),
                          10, f"emoji {line} px tall", after="loaded key=emoji:\U0001F600")
        self.shot(str(Path(tempfile.gettempdir(), "swarm-emoji.png")))
        self.focus()
        self.keys("ctrl+plus")
        wait_for(lambda: "[chat] zoom size=17" in self.wlog(), 5, "zoom in")
        zoomed = re.search(r"\[chat\] zoom size=17 line=(\d+)", self.wlog())[1]
        self.assertGreater(int(zoomed), int(line))
        wait_for(lambda: re.search(rf"loaded key=emoji:\U0001F600 frames=1 size=\d+x{zoomed}\b", self.wlog()), 10,
                 f"emoji {zoomed} px tall after zoom")
        self.assertNotIn("Traceback", self.wlog())

    def test_select_copy_and_keep_typing(self):
        self.start()
        self.post("ada", "copy these words")
        self.post("bix", "second line")
        self.wait_painted("shown bix:", 5, "messages painted")
        self.focus()
        xenv = dict(os.environ, DISPLAY=self.x.display)
        subprocess.run(["xdotool", "mousemove", "--sync", "5", "20", "mousedown", "1", "mousemove", "--sync", "400",
                        "20", "mousemove", "--sync", "690", "20", "mouseup", "1"], env=xenv, timeout=10)
        time.sleep(0.05)
        self.keys("ctrl+c")
        self.assertIn("ada: copy these words", self.clipboard("ada: copy these words"))
        self.type("typed after")
        self.sent("typed after", 1)
        subprocess.run(["xdotool", "mousemove", "--sync", "300", "300", "click", "1"], env=xenv, timeout=10)
        self.type("after a click")
        self.sent("after a click", 2)
        self.type("abc")
        self.keys("Left", "Left", "ctrl+c")
        self.assertIn("ada: copy these words", self.clipboard(), "no chat selection left, the box keeps its copy")
        self.assertNotIn("Traceback", self.wlog())

    def test_input_editing_keys(self):
        self.start()
        self.focus()
        cases = (("replaced", ("first draft", "ctrl+a", "replaced")),
                 ("one two", ("one two three", "ctrl+BackSpace")),
                 ("keep these words", ("keep these words", "ctrl+BackSpace", "ctrl+z")),
                 ("alpha", ("alpha beta", "ctrl+BackSpace", "ctrl+z", "ctrl+shift+z")),
                 ("gamma", ("gamma delta", "ctrl+BackSpace", "ctrl+z", "ctrl+y")),
                 ("rest", ("drop rest", "Home", "ctrl+Delete")),
                 ("abc", ("b", "Home", "a", "End", "c")),
                 ("x cut me", ("cut me", "ctrl+a", "ctrl+x", "x ", "ctrl+v")),
                 ("cut me", ("old", "ctrl+a", "ctrl+v")))
        for n, (_want, steps) in enumerate(cases, 1):
            for s in steps:
                self.keys(s) if s in ("Home", "End") or "+" in s else self.type(s)
            self.keys("Return")
            wait_for(lambda n=n: len(self.boss_texts()) >= n, 5, f"boss message {n}")
        self.assertEqual(self.boss_texts(), [want for want, _ in cases])
        self.type("copy box")
        self.keys("ctrl+a", "ctrl+c")
        self.assertEqual(self.clipboard("copy box"), "copy box", "ctrl+c copies the box selection")
        self.assertNotIn("Traceback", self.wlog())

    def box(self, name):
        # the left edge of the input box is plain input colour from top to bottom
        im = self.shot(f"{self.root}/{name}.png")
        px = im.load()
        return im, [y for y in range(im.height) if px[9, y] == (0x24, 0x24, 0x24)]

    def inked(self, im, top, bottom):
        px = im.load()
        return sum(1 for x in range(13, 600) for y in range(top, bottom) if min(px[x, y]) > 200)

    def test_input_wraps_and_grows_to_a_cap(self):
        self.start()
        wait_for(lambda: "[chat] ready" in self.wlog(), 10, "ready")
        self.focus()
        one = len(self.box("one")[1])
        words = " ".join(f"word{i:02}" for i in range(45))
        typed = [words[:70] + " zzend", words[70:] + " qqend", " more words past the cap still scroll into view"]
        self.type(typed[0])
        im, rows = self.box("two")
        line = len(rows) - one
        self.assertGreater(line, 10, f"box grows to two lines one={one} two={len(rows)}")
        self.assertGreater(self.inked(im, rows[-1] - line, rows[-1]), 20, "the last typed word shows on line two")
        for i, name in ((1, "cap"), (2, "cap2")):
            self.type(typed[i])
            im, rows = self.box(name)
            self.assertEqual(len(rows), one + 3 * line, f"box stops at four lines after part {i}")
            self.assertGreater(self.inked(im, rows[-1] - line, rows[-1]), 20, f"newest words visible after part {i}")
            self.assertGreater(self.inked(im, rows[0], rows[0] + line), 20, f"top line is whole text after part {i}")
        self.sent(" ".join("".join(typed).split()), 1)
        self.assertEqual(len(self.box("after")[1]), one, "box shrinks back to one line after sending")
        self.assertNotIn("Traceback", self.wlog())

    def test_selection_visible_with_text_cursor(self):
        self.start()
        self.post("ada", "select this whole line of words please")
        self.post("bix", "and this one is not selected")
        self.wait_painted("shown bix:", 5, "messages painted")
        im = self.shot(f"{self.root}/pre.png")
        px = im.load()
        ys = [y for y in range(60) if px[30, y] == (0x19, 0x19, 0x19)]
        y = (min(ys) + max(ys)) // 2
        xenv = dict(os.environ, DISPLAY=self.x.display)
        subprocess.run(["xdotool", "mousemove", "--sync", "5", str(y), "mousedown", "1", "mousemove", "--sync", "400",
                        str(y), "mousemove", "--sync", "690", str(y), "mouseup", "1"], env=xenv, timeout=10)
        time.sleep(0.05)
        im = self.shot(str(Path(SHOT).with_name("swarm-select.png")))
        px = im.load()
        sel = [(x, yy) for x in range(im.width) for yy in range(min(ys), max(ys) + 1) if px[x, yy] == (0x50, 0x50, 0x50)]
        self.assertGreater(len(sel), 300 * (max(ys) - min(ys)) // 2, "selection background shows over the row")
        xs = [p[0] for p in sel]
        bright = [1 for x in range(min(xs), max(xs)) for yy in range(min(ys), max(ys) + 1) if min(px[x, yy]) > 200]
        self.assertGreater(len(bright), 100, "selected text stays light")
        named = [1 for x in range(min(xs), max(xs)) for yy in range(min(ys), max(ys) + 1)
                 if max(px[x, yy]) - min(px[x, yy]) > 120 and x > 105]
        self.assertGreater(len(named), 50, "the sender name keeps its colour")
        self.assertNotIn((0x50, 0x50, 0x50), {px[x, max(ys) + 20] for x in range(im.width)}, "next row untouched")
        old = os.environ.get("DISPLAY")
        os.environ["DISPLAY"], os.environ["SWARM_EMOTE_CACHE"] = self.x.display, self.env["SWARM_EMOTE_CACHE"]
        os.environ["SWARM_CONFIG"] = self.env["SWARM_CONFIG"]
        try:
            import argparse
            import chat
            c = chat.Chat(argparse.Namespace(dir=self.root + "/g", room="g", font_size=16, geometry=None, pin=False,
                                             max_hours=0.01, poll_ms=300))
            self.assertEqual(c.text.cget("cursor"), "xterm", "text cursor over the chat")
            for opt in ("selectbackground", "inactiveselectbackground", "selectforeground"):
                self.assertEqual(c.entry.cget(opt), c.text.cget(opt), f"input {opt} matches the chat")
            c.tk.destroy()
        finally:
            os.environ.pop("SWARM_EMOTE_CACHE")
            os.environ.pop("SWARM_CONFIG")
            if old is None:
                os.environ.pop("DISPLAY")
            else:
                os.environ["DISPLAY"] = old

    def test_stop_kills_window(self):
        self.start()
        r = run("stop", "--room", "g", env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("chat.py", r.stdout)
        wait_for(lambda: not pgid_alive(self.pgid), 10, "window exit after stop")

    def move(self, x, y):
        env = dict(os.environ, DISPLAY=self.x.display)
        at = subprocess.run(["xdotool", "getmouselocation", "--shell"], env=env, capture_output=True, text=True,
                            timeout=10).stdout
        # older xdotool waits 15 s on --sync when the pointer is already there
        sync = [] if f"X={x}\nY={y}\n" in at else ["--sync"]
        subprocess.run(["xdotool", "mousemove", *sync, str(x), str(y)], env=env, timeout=10)

    def resize(self, w, h, x=0, y=0):
        wid = window_ids(self.x.display, "swarm: g")[0]
        subprocess.run(["xdotool", "windowmove", "--sync", wid, str(x), str(y), "windowsize", "--sync", wid, str(w), str(h)],
                       env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
        return wid

    def click_at(self, x, y):
        self.move(x, y)
        subprocess.run(["xdotool", "click", "1"], env=dict(os.environ, DISPLAY=self.x.display), timeout=10)

    def away(self, n):
        # off the window, so the text widget gets a leave
        self.move(1000, 760)
        wait_for(lambda: self.wlog().count("[chat] hover hidden why=leave") >= n, 5, f"hover hidden {n}")

    def cursor(self):
        return self.wlog().rpartition("[chat] cursor ")[2].split("\n", 1)[0]

    def bands(self, im):
        # message rows as (top, bottom, colour) from the left margin, the empty area joins the last
        px, out = im.load(), []
        rows = {(0x19, 0x19, 0x19), (0x22, 0x22, 0x22), (0x4c, 0x2c, 0x31), (0x50, 0x30, 0x35), (0x0e, 0x43, 0x71),
                (0x13, 0x48, 0x76)}
        for y in range(im.height):
            c = px[2, y]
            if out and c == out[-1][2] and out[-1][1] == y - 1:
                out[-1][1] = y
            elif c in rows:
                out.append([y, y, c])
        return [b for b in out if b[1] - b[0] > 10]

    def last_light(self, im, band):
        # the rightmost light pixel of a row, where each test puts the thing to hover
        px = im.load()
        hits = [(x, y) for y in range(band[0], band[1] + 1) for x in range(700) if min(px[x, y]) > 170]
        x = max(h[0] for h in hits)
        ys = [h[1] for h in hits if h[0] > x - 12]
        return x - 4, (min(ys) + max(ys)) // 2

    def test_image_hover_full_size_and_hidden_on_leave(self):
        from PIL import Image
        big = Path(self.root, "big.png")
        Image.new("RGB", (900, 600), (200, 30, 180)).save(big)
        self.start()
        swarmlib.post("g", "pixel", "the new look", image=str(big))
        self.wait_painted("[chat] image shown path=", 10, "thumbnail")
        im = self.shot(f"{self.root}/pre.png")
        px = im.load()
        pink = [(x, y) for x in range(0, im.width, 4) for y in range(0, im.height, 4) if px[x, y] == (200, 30, 180)]
        self.move((min(p[0] for p in pink) + max(p[0] for p in pink)) // 2, min(p[1] for p in pink) + 20)
        wait_for(lambda: f"[chat] hover kind=image path={big} size=800x533" in self.wlog(), 5, "image hover")
        wait_for(lambda: "[chat] hover mapped" in self.wlog(), 5, "image hover mapped")
        im = self.shot(str(Path(SHOT).with_name("swarm-hover-image.png")))
        px = im.load()
        wide = [y for y in range(im.height) if sum(px[x, y] == (200, 30, 180) for x in range(im.width)) >= 800]
        self.assertEqual(len(wide), 533, f"full size frame capped at 800, window.log:\n{self.wlog()[-1500:]}")
        self.assertIn("[chat] cursor kind=image value=hand2", self.wlog())
        self.away(1)
        wait_for(lambda: self.cursor() == "kind=none value=xterm", 5, "text cursor back")
        time.sleep(0.05)
        im = self.shot(f"{self.root}/post.png")
        px = im.load()
        self.assertEqual([y for y in range(0, im.height, 8) if px[600, y] == (200, 30, 180)], [], "frame hidden")
        self.assertNotIn("Traceback", self.wlog())

    def test_image_hover_keeps_full_size_centred_on_a_small_window(self):
        from PIL import Image
        big = Path(self.root, "big.png")
        Image.new("RGB", (900, 600), (200, 30, 180)).save(big)
        self.start()
        self.resize(600, 700, 200, 30)
        swarmlib.post("g", "pixel", "the new look", image=str(big))
        self.wait_painted("[chat] image shown path=", 10, "thumbnail")
        im = self.shot(f"{self.root}/pre.png")
        px = im.load()
        pink = [(x, y) for x in range(0, im.width, 4) for y in range(0, im.height, 4) if px[x, y] == (200, 30, 180)]
        x, y = (min(p[0] for p in pink) + max(p[0] for p in pink)) // 2, min(p[1] for p in pink) + 20
        self.move(x, y)
        wait_for(lambda: f"[chat] hover kind=image path={big} size=" in self.wlog(), 5, "image hover")
        line = [l for l in self.wlog().splitlines() if "hover kind=image" in l][-1]
        self.assertIn("size=800x533 box=802x535+", line, "full size, not cut to the window")
        box = line.split(" box=")[1]
        self.assertEqual(box, f"802x535+{200 + (600 - 802) // 2}+{y + 16}", "centred on the window, below the pointer")
        self.assertNotIn("Traceback", self.wlog())

    def test_mention_hover_and_late_mention_colour(self):
        import chat
        self.emote_fixture()
        self.start()
        self.post("boss", "ship the parser first `lex.py` catJAM")
        self.post("ada", "@zed check this")
        self.wait_painted("shown ada: @zed check this", 5, "early mention")
        early = self.shot(f"{self.root}/early.png")
        self.assertNotIn("colour name=zed", self.wlog())
        self.post("zed", "zed here")
        self.post("ada", "on it @THE_BOSS")
        self.wait_painted("shown ada: on it @THE_BOSS", 5, "boss mention")
        im = self.shot(str(Path(SHOT).with_name("swarm-mention-colour.png")))
        line = [l for l in self.wlog().splitlines() if "colour name=zed" in l][0]
        self.assertIn("mentions=1", line)
        zed = tuple(int(line.split("colour=#")[1][i:i + 2], 16) for i in (0, 2, 4))
        bands = self.bands(im)
        self.assertEqual(len(bands), 5, f"four rows and the empty area {bands}")
        row = lambda shot, b: {shot.load()[x, y] for x in range(150, 700) for y in range(b[0], b[1] + 1)}
        self.assertNotIn(zed, row(early, bands[1]), "unknown name stays white")
        self.assertIn(zed, row(im, bands[1]), "first post recolours the earlier mention")
        gold, px = (0xff, 0xd7, 0x5f), im.load()
        hits = [(x, y) for x in range(150, 700) for y in range(bands[3][0], bands[3][1] + 1) if px[x, y] == gold]
        self.move(sum(h[0] for h in hits) // len(hits), sum(h[1] for h in hits) // len(hits))
        wait_for(lambda: "[chat] hover kind=mention name=boss reply=THE_BOSS: ship the parser first" in self.wlog(), 5,
                 "mention hover")
        wait_for(lambda: "[chat] hover mapped" in self.wlog(), 5, "mention hover mapped")
        im = self.shot(str(Path(SHOT).with_name("swarm-hover-mention.png")))
        px = im.load()
        under = lambda f: [y for x in range(im.width) for y in range(bands[3][1] + 1, im.height) if f(px[x, y])]
        self.assertTrue(under(lambda p: p == gold), "replied name in gold inside the frame under the row")
        self.assertGreater(len(under(lambda p: near(p, chat.CODE))), 20, "code chip styled like the chat row")
        self.assertGreater(len(under(MAGENTA)), 100, "emote drawn as an image")
        self.assertIn("[chat] cursor kind=mention value=hand2", self.wlog())
        maps = [l for l in self.wlog().splitlines() if "[chat] hover mapped" in l]
        self.assertEqual(len(maps), 1, f"mapped once per show {maps}")
        x, y = map(int, maps[0].split("at=")[1].split(","))
        self.assertTrue(0 <= x < 1024 and 0 <= y < 768, f"mapped on screen {maps}")
        self.assertNotIn("-10000", self.wlog())
        self.away(1)
        self.post("cog", "@nobody around?")
        self.wait_painted("shown cog:", 5, "row without a reply")
        im = self.shot(f"{self.root}/nobody.png")
        self.move(*self.last_light(im, self.bands(im)[4]))
        time.sleep(0.15)
        self.assertNotIn("hover kind=mention name=nobody", self.wlog(), "nothing earlier means no frame")
        self.assertEqual(self.cursor(), "kind=none value=xterm", "no hand without a reply")
        self.assertNotIn("Traceback", self.wlog())

    def test_click_name_inserts_mention(self):
        self.start()
        self.post("ada", "hello")
        self.post("boss", "keep going")
        self.post("cog", "on it @ada")
        self.wait_painted("shown cog: on it @ada", 5, "three rows")
        im = self.shot(f"{self.root}/names.png")
        line = [l for l in self.wlog().splitlines() if "colour name=ada" in l][0]
        bands, px = self.bands(im), im.load()
        spot = lambda band, colour: [(x, y) for x in range(700) for y in range(band[0], band[1] + 1) if px[x, y] == colour]
        colour = tuple(int(line.split("colour=#")[1][i:i + 2], 16) for i in (0, 2, 4))
        ada, mention = spot(bands[0], colour), spot(bands[2], colour)
        boss = spot(bands[1], (0xff, 0xd7, 0x5f))
        centre = lambda hits: (sum(h[0] for h in hits) // len(hits), sum(h[1] for h in hits) // len(hits))
        click = lambda hits: self.click_at(*centre(hits))
        self.move(*centre(ada))
        wait_for(lambda: self.cursor() == "kind=name value=hand2", 5, "hand over a name")
        self.focus()
        self.type("hey")
        click(ada)
        wait_for(lambda: "[chat] click name=ada" in self.wlog(), 5, "click log")
        self.type("go")
        self.sent("hey @ada go", 2)
        self.type("x ")
        click(ada)
        self.type("y")
        self.sent("x @ada y", 3)
        self.type("go")
        self.keys("Home")
        click(ada)
        self.sent("@ada go", 4)
        self.type("z")
        click(boss)
        click(mention)
        x, y = centre(ada)
        subprocess.run(["xdotool", "mousemove", "--sync", str(x + 200), str(y), "mousedown", "1", "mousemove",
                        "--sync", str(x), str(y), "mouseup", "1"], env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
        time.sleep(0.15)
        self.sent("z", 5)
        self.assertEqual(self.wlog().count("[chat] click name="), 3, "own boss line and mentions do nothing")
        self.assertNotIn("Traceback", self.wlog())

    def test_code_style_and_hover(self):
        import chat
        repo = Path(self.root, "repo")
        repo.mkdir()
        head = code_repo(repo)
        (repo / "sub").mkdir()
        self.start(cwd=repo / "sub")
        self.post("ada", "look at `src/lex.py:20`")
        self.post("bix", "it is `tokenize`")
        self.post("cog", f"landed in {head[:9]}")
        self.post("dee", "see lex.py:30")
        (repo / "src" / "wide.py").write_text("wide = '" + "w" * 300 + "'  # far\n")
        subprocess.run(["git", "-C", str(repo), "add", "src/wide.py"], check=True, timeout=10)
        self.post("eve", "and `src/wide.py`")
        self.wait_painted(lambda l: l.count("[chat] lookup ") >= 5, 10, "lookups", after="[chat] lookup ")
        im = self.shot(str(Path(SHOT).with_name("swarm-code.png")))
        px, bands = im.load(), self.bands(im)
        self.assertEqual(len(bands), 5, f"five rows, the last joins the empty area {bands}")
        self.assertGreater(sum(near(px[x, y], chat.CODE) for x in range(700) for y in range(bands[0][0], bands[0][1])),
                           20, "code span has its own colour")
        dim = tuple(int(chat.LINK[i:i + 2], 16) for i in (1, 3, 5))
        for b in bands[2:4]:
            run = max(sum(1 for x in range(150, 700) if px[x, y] == dim) for y in range(b[0], b[1]))
            self.assertGreater(run, 40, f"bare ref underlined in row {b}")
        rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        want = [("ref=src/lex.py:20 kind=file title=src/lex.py:20 lines=12 font=14", "swarm-hover-code-file.png", None),
                ("ref=tokenize kind=def title=src/lex.py:30 lines=", "swarm-hover-code-def.png", chat.SYNTAX_FG["kw"]),
                (f"ref={head[:9]} kind=commit title={head[:7]} t ", "swarm-hover-commit.png", chat.SYNTAX_FG["add"]),
                ("ref=lex.py:30 kind=file title=src/lex.py:30 lines=", "swarm-hover-bare-file.png",
                 chat.SYNTAX_FG["name"]),
                ("ref=src/wide.py kind=file title=src/wide.py lines=1 ", "swarm-hover-code-wide.png", None)]
        for n, (b, (line, name, colour)) in enumerate(zip(bands, want), 1):
            self.move(*self.last_light(im, b))
            wait_for(lambda: f"[chat] hover kind=code {line}" in self.wlog(), 5, f"code hover {line}")
            self.assertEqual(self.wlog().count("[chat] cursor kind=code value=hand2"), n, "hand over each ref")
            wait_for(lambda n=n: self.wlog().count("[chat] hover mapped") >= n, 5, f"code hover mapped {line}")
            shot = self.shot(str(Path(SHOT).with_name(name)))
            box = [l for l in self.wlog().splitlines() if f"hover kind=code {line}" in l][-1].split(" box=")[1]
            size, x, y = box.split("+")
            w, h = map(int, size.split("x"))
            self.assertTrue(0 <= int(x) and int(x) + w <= 1024 and 0 <= int(y) and int(y) + h <= 768, f"on screen {box}")
            self.assertLess(w, 1024, f"fits by its own width, not cut by the screen {box}")
            if colour:
                hits = sum(shot.load()[xx, yy] == rgb(colour) for xx in range(int(x), int(x) + w)
                           for yy in range(int(y), int(y) + h))
                self.assertGreater(hits, 5, f"{colour} drawn in {name}")
            self.away(n)
        self.move(*self.last_light(im, bands[0]))
        wait_for(lambda: self.wlog().count("hover kind=code ref=src/lex.py:20") == 2, 5, "hover again")
        subprocess.run(["xdotool", "click", "4"], env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
        wait_for(lambda: "[chat] hover hidden why=scroll" in self.wlog(), 5, "hidden on scroll")
        self.assertNotIn("Traceback", self.wlog())

    def click_refs(self, cfg):
        # a file chip, a file whose reveal fails and a bare commit, each clicked, returns what was run
        Path(self.env["SWARM_CONFIG"]).write_text(json.dumps(cfg))
        repo = Path(self.root, "repo")
        repo.mkdir()
        head = code_repo(repo)
        (repo / "src" / "other.py").write_text("y = 1\n")
        subprocess.run(["git", "-C", str(repo), "add", "src/other.py"], check=True, timeout=10)
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", "git@github.com:own/proj.git"], check=True,
                       timeout=10)
        subprocess.run(["git", "-C", str(repo), "update-ref", "refs/remotes/origin/main", head], check=True, timeout=10)
        captured = self.fake_opener('case "$*" in *other.py*) exit 1;; esac')
        self.start(cwd=repo)
        self.post("ada", "see `src/lex.py`")
        self.post("bix", "and `src/other.py`")
        self.post("cog", f"landed in {head[:9]}")
        on = cfg.get("click_files", True)
        self.click_rows([0, 1, 2], 3, opens=3 if on else 0, captured=(captured, 4 if on else 0))
        return repo.resolve(), head, captured.read_text().splitlines() if captured.exists() else []

    def fake_opener(self, extra=""):
        # stands in for every program a click runs, one line of arguments per call
        captured = Path(self.root, "captured.txt")
        opener = Path(self.root, "fake-open")
        opener.write_text(f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> {captured}\n{extra}\n')
        opener.chmod(0o755)
        self.env["SWARM_OPEN"] = str(opener)
        return captured

    def click_rows(self, rows, lookups, opens=0, captured=None):
        self.wait_painted(lambda l: l.count("[chat] lookup ") >= lookups, 10, "lookups", after="[chat] lookup ")
        im = self.shot(f"{self.root}/click.png")
        bands = self.bands(im)
        for row in rows:
            n = self.wlog().count("[chat] hover kind=code ") + 1
            self.move(*self.last_light(im, bands[row]))
            wait_for(lambda: self.wlog().count("[chat] hover kind=code ") >= n, 5, f"hover over row {row}")
            hidden = self.wlog().count("[chat] hover hidden why=")
            subprocess.run(["xdotool", "click", "1"], env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
            self.move(1000, 760)
            wait_for(lambda: self.wlog().count("[chat] hover hidden why=") > hidden, 5, f"hover hidden after row {row}")
        if opens:
            wait_for(lambda: self.wlog().count("[chat] open kind=") >= opens, 10, "open logs")
        if captured and captured[1]:
            path, count = captured
            wait_for(lambda: path.exists() and len(path.read_text().splitlines()) >= count, 10, "captured opener calls")
        if not opens and not (captured and captured[1]):
            time.sleep(0.15)
        self.assertNotIn("Traceback", self.wlog())

    def test_click_commit_opens_github_only_once_on_origin(self):
        repo = Path(self.root, "repo")
        repo.mkdir()
        pushed = code_repo(repo)
        git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "remote", "add", "origin", "git@github.com:own/proj.git"], check=True, timeout=10)
        subprocess.run([*git, "update-ref", "refs/remotes/origin/main", pushed], check=True, timeout=10)
        (repo / "src" / "lex.py").write_text("".join(f"z{i} = {i}\n" for i in range(600)))
        subprocess.run([*git, "commit", "-q", "-am", "Grow the lexer"], check=True, timeout=10,
                       env=os.environ | COMMIT_ENV)
        local = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()
        subprocess.run([*git, "update-ref", "refs/remotes/fork/main", local], check=True, timeout=10)
        captured = self.fake_opener()
        self.start(cwd=repo)
        self.post("ada", f"pushed {pushed[:9]}")
        self.post("bix", f"local {local[:9]}")
        self.click_rows([0, 1], 2, opens=2, captured=(captured, 2))
        subprocess.run([*git, "remote", "set-url", "origin", "git@gitlab.com:own/proj.git"], check=True, timeout=10)
        self.click_rows([0], 2, opens=3, captured=(captured, 3))
        room = Path(self.root, "g")
        self.assertEqual(captured.read_text().splitlines(),
                         [f"https://github.com/own/proj/commit/{pushed}", str(room / f"commit-{local[:7]}.patch"),
                          str(room / f"commit-{pushed[:7]}.patch")])
        self.assertIn(f"[chat] open kind=commit sha={local} why=not on origin file={room}/commit-{local[:7]}.patch",
                      self.wlog())
        self.assertIn(f"[chat] open kind=commit sha={pushed} why=no github origin file={room}/commit-{pushed[:7]}.patch",
                      self.wlog())
        text = (room / f"commit-{local[:7]}.patch").read_text().splitlines()
        self.assertTrue(text[0].startswith(f"commit {local}"), text[0])
        self.assertIn("+++ b/src/lex.py", text)
        self.assertEqual(len(text), 401, "capped with a note")

    def test_click_shows_files_and_opens_commits(self):
        repo, head, got = self.click_refs({})
        show = ("call --session --dest org.freedesktop.FileManager1 --object-path /org/freedesktop/FileManager1 "
                "--method org.freedesktop.FileManager1.ShowItems ['{}'] ")
        self.assertEqual(got, [show.format((repo / "src" / "lex.py").as_uri()),
                               show.format((repo / "src" / "other.py").as_uri()), str(repo / "src"),
                               f"https://github.com/own/proj/commit/{head}"])
        self.assertIn(f"[chat] open kind=file path={repo}/src/lex.py with=gdbus code=0", self.wlog())
        self.assertIn(f"[chat] open kind=commit sha={head} url=https://github.com/own/proj/commit/{head}", self.wlog())

    def test_bare_names_link_to_their_definition(self):
        import chat
        import settings
        repo = Path(self.root, "repo")
        repo.mkdir()
        code_repo(repo)
        (repo / "src" / "t.py").write_text("def test_click_commit_opens(self):\n    pass\n")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True, timeout=10)
        captured = self.fake_opener()
        self.start(cwd=repo)
        self.post("ada", "the parser fails in test_click_commit_opens")
        self.post("bix", "the lexer: lex.tokenize and tokenize() but no_such_def")
        self.post("cog", " ".join(f"step_{i}" for i in range(9)))
        self.wait_painted(lambda l: "shown cog:" in l and l.count("[chat] lookup ") >= 10,
                          10, "lookups", after="[chat] lookup ")
        lookups = [l.split(" ms=")[0] for l in self.wlog().splitlines() if l.startswith("[chat] lookup ")]
        self.assertEqual(sorted(lookups), sorted(
            ["[chat] lookup ref=test_click_commit_opens kind=def", "[chat] lookup ref=lex.tokenize kind=def",
             "[chat] lookup ref=tokenize() kind=def", "[chat] lookup ref=no_such_def kind=none"] +
            [f"[chat] lookup ref=step_{i} kind=none" for i in range(settings.DEFAULTS["bare_names"])]))
        im = self.shot(str(Path(SHOT).with_name("swarm-bare-names.png")))
        px, bands = im.load(), self.bands(im)
        dim = tuple(int(chat.LINK[i:i + 2], 16) for i in (1, 3, 5))
        run = lambda b: max(sum(1 for x in range(150, 700) if px[x, y] == dim) for y in range(b[0], b[1]))
        self.assertGreater(run(bands[0]), 100, "bare test name underlined")
        self.assertLess(run(bands[2]), 10, "names without a def stay plain")
        self.move(*self.last_light(im, bands[0]))
        wait_for(lambda: "[chat] hover kind=code ref=test_click_commit_opens kind=def title=src/t.py:1" in self.wlog(),
                 5, "def hover")
        subprocess.run(["xdotool", "click", "1"], env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
        wait_for(lambda: captured.exists() and "t.py" in captured.read_text(), 5, "def file shown")
        self.assertIn((repo.resolve() / "src" / "t.py").as_uri(), captured.read_text())
        self.assertNotIn("Traceback", self.wlog())

    def test_click_off_by_setting(self):
        _, _, got = self.click_refs({"click_files": False, "click_commits": False})
        self.assertEqual(got, [])
        self.assertEqual(self.wlog().count("[chat] hover kind=code "), 3, "hover still works")

    def test_click_hides_the_hover_before_the_opener_runs(self):
        repo = Path(self.root, "repo")
        repo.mkdir()
        head = code_repo(repo)
        seen = Path(self.root, "seen.txt")
        self.fake_opener(f"echo visible=$(timeout 5 xdotool search --onlyvisible --name '^swarm hover$' | wc -l) >> {seen}")
        self.start(cwd=repo)
        self.post("ada", "see `src/lex.py`")
        self.post("bix", f"landed in {head[:9]}")
        self.wait_painted(lambda l: l.count("[chat] lookup ") >= 2, 10, "lookups", after="[chat] lookup ")
        bands = self.bands(self.shot(f"{self.root}/click.png"))
        for n, row in enumerate([0, 1], 1):
            self.move(*self.last_light(self.shot(f"{self.root}/click.png"), bands[row]))
            wait_for(lambda: self.wlog().count("[chat] hover mapped") >= n, 5, f"hover shown over row {row}")
            subprocess.run(["xdotool", "click", "1"], env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
            wait_for(lambda: seen.exists() and len(seen.read_text().splitlines()) >= n, 5, f"opener ran for row {row}")
            self.assertEqual(seen.read_text().splitlines()[-1], "visible=0", f"hover gone when the opener starts {row}")
            self.assertEqual(self.wlog().count("[chat] hover hidden why=click"), n)
            self.move(1000, 760)
        self.assertNotIn("Traceback", self.wlog())

    def test_hover_never_covers_the_pointer_in_a_short_window(self):
        repo = Path(self.root, "repo")
        repo.mkdir()
        code_repo(repo)
        (repo / "src" / "tall.py").write_text("".join(f"t{i} = '{'t' * 150}'\n" for i in range(30)))
        subprocess.run(["git", "-C", str(repo), "add", "src/tall.py"], check=True, timeout=10)
        self.start(cwd=repo)
        self.resize(600, 260, 0, 250)
        self.post("ada", "filler one")
        self.post("bix", "filler two")
        self.post("cog", "see `src/tall.py:15`")
        self.wait_painted(("shown cog:", "[chat] lookup ref=src/tall.py:15"), 10, "ref row")
        im = self.shot(f"{self.root}/short.png")
        x, y = self.last_light(im, self.bands(im)[-1])
        self.assertTrue(250 + 60 < y < 250 + 200, f"ref at mid height {x},{y}")
        self.move(x, y)
        wait_for(lambda: "[chat] hover kind=code ref=src/tall.py:15" in self.wlog(), 5, "code hover")
        wait_for(lambda: "[chat] hover mapped" in self.wlog(), 5, "code hover mapped")
        time.sleep(0.15)
        tail = self.wlog().split("[chat] hover kind=code ref=src/tall.py:15", 1)[1]
        box = tail.splitlines()[0].split(" box=")[1]
        size, bx, by = box.split("+")
        bw, bh = map(int, size.split("x"))
        bx, by = int(bx), int(by)
        self.assertFalse(bx <= x < bx + bw and by <= y < by + bh, f"hover {box} covers the pointer {x},{y}")
        self.assertNotIn("hover hidden", tail, "no hide and show churn")
        self.assertNotIn("hover kind=", tail, "no hide and show churn")
        self.assertNotIn("Traceback", self.wlog())

    def test_image_click_hides_the_hover_before_the_viewer_runs(self):
        from PIL import Image
        big = Path(self.root, "big.png")
        Image.new("RGB", (900, 600), (200, 30, 180)).save(big)
        seen = Path(self.root, "seen.txt")
        self.fake_opener(f"echo visible=$(timeout 5 xdotool search --onlyvisible --name '^swarm hover$' | wc -l) >> {seen}")
        self.start()
        swarmlib.post("g", "pixel", "the new look", image=str(big))
        self.wait_painted("[chat] image shown path=", 10, "thumbnail")
        im = self.shot(f"{self.root}/pre.png")
        px = im.load()
        pink = [(x, y) for x in range(0, im.width, 4) for y in range(0, im.height, 4) if px[x, y] == (200, 30, 180)]
        self.move((min(p[0] for p in pink) + max(p[0] for p in pink)) // 2, min(p[1] for p in pink) + 20)
        wait_for(lambda: "[chat] hover mapped" in self.wlog(), 5, "image hover shown")
        subprocess.run(["xdotool", "click", "1"], env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
        wait_for(lambda: seen.exists() and seen.read_text().strip(), 5, "viewer ran")
        self.assertEqual(seen.read_text().splitlines(), ["visible=0"], "hover gone when the viewer starts")
        self.assertIn("[chat] hover hidden why=click", self.wlog())
        self.assertNotIn("Traceback", self.wlog())

    def test_code_hover_stays_inside_the_chat_window(self):
        repo = Path(self.root, "repo")
        repo.mkdir()
        code_repo(repo)
        self.start(cwd=repo)
        wid = self.resize(600, 420)
        env = dict(os.environ, DISPLAY=self.x.display)
        for i in range(20):
            self.post("ada", f"filler {i}")
        self.post("bix", "the lexer moved, see `src/lex.py:20`")
        self.wait_painted(("shown bix:", "[chat] lookup ref=src/lex.py:20"), 10, "ref row")
        geo = subprocess.run(["xdotool", "getwindowgeometry", "--shell", wid], env=env, capture_output=True, text=True,
                             timeout=10).stdout
        g = dict(l.split("=") for l in geo.split())
        wx, wy, ww, wh = (int(g[k]) for k in ("X", "Y", "WIDTH", "HEIGHT"))
        im = self.shot(str(Path(SHOT).with_name("swarm-hover-edge.png")))
        x, y = self.last_light(im, self.bands(im)[-1])
        self.assertGreater(x, wx + ww - 300, f"ref sits near the right edge of {ww}x{wh}+{wx}+{wy}")
        self.assertGreater(y, wy + wh - 140, f"ref sits near the bottom edge of {ww}x{wh}+{wx}+{wy}")
        self.move(x, y)
        wait_for(lambda: "[chat] hover kind=code ref=src/lex.py:20" in self.wlog(), 5, "code hover")
        wait_for(lambda: "[chat] hover mapped" in self.wlog(), 5, "code hover mapped")
        self.shot(str(Path(SHOT).with_name("swarm-hover-edge.png")))
        box = [l for l in self.wlog().splitlines() if "hover kind=code ref=src/lex.py:20" in l][-1].split(" box=")[1]
        size, bx, by = box.split("+")
        bw, bh = map(int, size.split("x"))
        bx, by = int(bx), int(by)
        self.assertTrue(wx <= bx and bx + bw <= wx + ww and wy <= by and by + bh <= wy + wh,
                        f"hover {box} inside chat {ww}x{wh}+{wx}+{wy}")
        self.assertLessEqual(bx + bw, x, f"flipped left of the pointer {x},{y}: {box}")
        self.assertNotIn("Traceback", self.wlog())

    def test_command_chips_coloured(self):
        import chat
        self.start()
        self.post("ada", 'run `swarm post --room r --as x "hi"`')
        self.post("bix", "then `git show --stat HEAD~1`")
        self.post("cog", "see `tokenize` and `src/lex.py`")
        self.wait_painted("shown cog:", 10, "rows")
        im = self.shot(str(Path(SHOT).with_name("swarm-command-chips.png")))
        px, bands = im.load(), self.bands(im)
        rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        self.assertTrue(all(min(rgb(c)) > 170 for c in chat.CHIP_FG.values()), "chip colours count as light text")
        # counted right of the badge, its teal edge can match a chip colour
        count = lambda b, kind, tol=12: sum(near(px[x, y], chat.CHIP_FG.get(kind, chat.CODE), tol)
                                            for x in range(100, 700) for y in range(b[0], b[1]))
        self.assertGreater(count(bands[0], "plain"), 5, "plain chip words in the code colour")
        self.assertEqual({px[x, bands[0][0] + 1] for x in range(150, 700)}, {px[5, bands[0][0] + 1]},
                         "no block behind a command chip")
        for b in bands[:2]:
            self.assertGreater(count(b, "flag"), 5, f"flag colour in row {b}")
            self.assertGreater(count(b, "cmd"), 5, f"command colour in row {b}")
        self.assertGreater(count(bands[0], "str"), 5, "quoted string colour")
        # exact here, the name colour can sit near a chip colour
        self.assertEqual([count(bands[2], k, 0) for k in ("cmd", "flag", "path")], [0, 0, 0],
                         "ident and file ref plain")
        self.assertNotIn("Traceback", self.wlog())

    def test_bare_files_fences_and_syntax_chips(self):
        import chat
        plain = Path(tempfile.mkdtemp(prefix="swarm-plain-"))
        self.addCleanup(shutil.rmtree, plain, ignore_errors=True)
        self.start(cwd=plain)
        self.post("ada", "see chat.py and .gitignore")
        self.post("bix", "run `def tokenize(s): return 42`")
        self.post("cog", "check ``a `b` c`` and `src/lex.py:20`")
        self.post("dee", "```class Foo: return True```")
        self.post("eve", "visit https://x.org/a.py today")
        self.wait_painted("shown eve:", 10, "rows")
        im = self.shot(str(Path(SHOT).with_name("swarm-syntax-chips.png")))
        px, bands = im.load(), self.bands(im)
        count = lambda b, colour, tol=12: sum(near(px[x, y], colour, tol)
                                              for x in range(100, 700) for y in range(b[0], b[1]))
        self.assertGreater(count(bands[0], chat.CHIP_FG["path"]), 5, "bare file and dotfile coloured without repo")
        self.assertEqual(count(bands[0], chat.LINK, 0), 0, "unlinked bare files are not underlined without repo")
        self.assertGreater(count(bands[1], chat.SYNTAX_FG["kw"]), 5, "syntax keyword coloured in code chip")
        self.assertGreater(count(bands[1], chat.SYNTAX_FG["name"]), 5, "syntax name coloured in code chip")
        self.assertGreater(count(bands[2], chat.CODE), 5, "double-backtick chip and file chip styled")
        self.assertGreater(count(bands[3], chat.SYNTAX_FG["kw"]), 5, "triple-backtick keywords coloured")
        self.assertEqual(count(bands[3], chat.CHIP_FG["cmd"], 0), 0, "triple-backtick class not treated as shell cmd")
        self.assertEqual(count(bands[4], chat.CHIP_FG["path"], 0), 0, "url path not styled as file")
        self.assertNotIn("Traceback", self.wlog())

    def test_code_chip_sits_inside_the_text_line(self):
        import chat
        self.start()
        self.post("ada", "try `--resume` next")
        self.wait_painted("shown ada: try `--resume` next", 5, "chip row")
        im = self.shot(str(Path(SHOT).with_name("swarm-chip.png")))
        px, band = im.load(), self.bands(im)[0]
        code_fg = tuple(int(chat.CODE[i:i + 2], 16) for i in (1, 3, 5))
        chip = [(x, y) for x in range(im.width) for y in range(band[0], band[1] + 1) if px[x, y] == code_fg]
        self.assertTrue(chip, "chip in its own colour")
        xs, ys = [x for x, _ in chip], [y for _, y in chip]
        light = {y for x in range(60, 200) for y in range(band[0], band[1] + 1) if min(px[x, y]) > 200}
        self.assertLessEqual(max(ys) - min(ys), max(light) - min(light), "chip glyphs no taller than the text")
        self.assertEqual({px[x, band[0] + 1] for x in range(min(xs), max(xs))}, {px[5, band[0] + 1]},
                         "no block behind the chip")

    def test_hovers_off_by_setting(self):
        import chat
        Path(self.env["SWARM_CONFIG"]).write_text(json.dumps(
            {"image_hover": False, "mention_hover": False, "code_style": False, "code_hover": False}))
        from PIL import Image
        big = Path(self.root, "big.png")
        Image.new("RGB", (900, 600), (200, 30, 180)).save(big)
        repo = Path(self.root, "repo")
        repo.mkdir()
        code_repo(repo)
        self.start(cwd=repo)
        self.post("boss", "ship it")
        self.post("ada", "on it @THE_BOSS")
        self.post("bix", "look at `src/lex.py:20`")
        swarmlib.post("g", "pixel", "", image=str(big))
        self.wait_painted("[chat] image shown path=", 10, "thumbnail")
        im = self.shot(str(Path(SHOT).with_name("swarm-hover-off.png")))
        px, bands = im.load(), self.bands(im)
        code_fg = tuple(int(chat.CODE[i:i + 2], 16) for i in (1, 3, 5))
        self.assertLess(sum(px[x, y] == code_fg for x in range(700) for y in range(bands[2][0], bands[2][1])), 5,
                        "no code style")
        pink = [(x, y) for x in range(0, im.width, 4) for y in range(0, im.height, 4) if px[x, y] == (200, 30, 180)]
        gold = [(x, y) for x in range(150, 700) for y in range(*bands[1][:2]) if px[x, y] == (0xff, 0xd7, 0x5f)]
        for xy in (gold[len(gold) // 2], self.last_light(im, bands[2]), pink[len(pink) // 2]):
            self.move(*xy)
            time.sleep(0.15)
        self.assertNotIn("[chat] hover kind", self.wlog())
        self.assertNotIn("[chat] lookup", self.wlog())
        self.assertNotIn("Traceback", self.wlog())

    def check_hover_setting(self, key):
        import chat
        from PIL import Image
        big = Path(self.root, "big.png")
        Image.new("RGB", (900, 600), (200, 30, 180)).save(big)
        repo = Path(self.root, "repo")
        repo.mkdir()
        code_repo(repo)
        code_fg = tuple(int(chat.CODE[i:i + 2], 16) for i in (1, 3, 5))
        kinds = {"mention_hover": "mention", "code_hover": "code", "image_hover": "image"}
        Path(self.env["SWARM_CONFIG"]).write_text(json.dumps({key: False} if key else {}))
        self.start(cwd=repo)
        self.post("boss", "ship it")
        self.post("ada", "on it @THE_BOSS")
        self.post("bix", "look at `src/lex.py:20`")
        swarmlib.post("g", "pixel", "", image=str(big))
        need = ["[chat] image shown path="]
        if key != "code_hover":
            need.append("[chat] lookup ref=src/lex.py:20")
        self.wait_painted(need, 10, "rows and lookups")
        im = self.shot(f"{self.root}/off.png")
        px, bands = im.load(), self.bands(im)
        centre = lambda pts: (sum(p[0] for p in pts) // len(pts), sum(p[1] for p in pts) // len(pts))
        gold = [(x, y) for x in range(150, 700) for y in range(*bands[1][:2]) if px[x, y] == (0xff, 0xd7, 0x5f)]
        chip = [(x, y) for x in range(150, 700) for y in range(*bands[2][:2]) if px[x, y] == code_fg]
        pink = [(x, y) for x in range(0, im.width, 4) for y in range(0, im.height, 4) if px[x, y] == (200, 30, 180)]
        for kind, pts in (("mention", gold), ("code", chip), ("image", pink)):
            n = self.wlog().count(f"[chat] hover kind={kind} ") + 1
            x, y = centre(pts)
            self.move(x, min(py for _, py in pts) + 20 if kind == "image" else y)
            if kind == kinds.get(key):
                time.sleep(0.15)
            else:
                wait_for(lambda k=kind, n=n: self.wlog().count(f"[chat] hover kind={k} ") >= n, 5, f"{kind} hover")
            hidden = self.wlog().count("[chat] hover hidden why=")
            self.move(1000, 760)
            if kind != kinds.get(key):
                wait_for(lambda h=hidden: self.wlog().count("[chat] hover hidden why=") > h, 5, f"{kind} leave")
        shown = {k for k in kinds.values() if f"[chat] hover kind={k} " in self.wlog()}
        self.assertEqual(shown, set(kinds.values()) - {kinds.get(key)}, f"{key} false hides only its own hover")
        self.assertNotIn("Traceback", self.wlog())

    def test_hover_setting_default_shows_all_hovers(self):
        self.check_hover_setting(None)

    def test_hover_setting_mention_off_hides_only_mention(self):
        self.check_hover_setting("mention_hover")

    def test_hover_setting_code_off_hides_only_code(self):
        self.check_hover_setting("code_hover")

    def test_hover_setting_image_off_hides_only_image(self):
        self.check_hover_setting("image_hover")

    def shown_times(self, names, secs):
        # when each sender's line first shows, polled from the log
        seen, end = {}, time.monotonic() + secs
        while len(seen) < len(names) and time.monotonic() < end:
            log = self.wlog()
            for n in names:
                if n not in seen and f"[chat] shown {n}:" in log:
                    seen[n] = (time.monotonic(), log.index(f"[chat] shown {n}:"))
            time.sleep(0.02)
        return seen

    def test_agent_lines_trickle_in_order(self):
        self.env.pop("SWARM_POLL_MS", None)
        self.env.pop("SWARM_HOVER_MS", None)
        self.env["SWARM_DELAY_SEED"] = "7"
        Path(self.root, "g").mkdir()
        Path(self.root, "g", "chat.jsonl").write_text("")
        swarmlib.post("g", "old", "from before the window")
        self.start(instant=False)
        wait_for(lambda: "[chat] ready" in self.wlog(), 10, "ready")
        log = self.wlog()
        self.assertIn("shown old:", log.split("[chat] ready")[0], "history replays at once")
        self.assertNotIn("[chat] delay", log)
        sent = time.monotonic()
        for who, text in (("ada", "first"), ("bix", "second, a bit longer than the first one"), ("cog", "third")):
            self.post(who, text)
        seen = self.shown_times(["ada", "bix", "cog"], 10)
        self.assertEqual(sorted(seen, key=lambda n: seen[n][1]), ["ada", "bix", "cog"], f"in order {seen}")
        waits = [seen[n][0] - sent for n in ("ada", "bix", "cog")]
        self.assertTrue(all(0.3 <= w <= 2.0 + 0.5 for w in waits), f"delays inside the bounds {waits}")
        self.assertLess(waits[0], waits[1], "a burst is staggered")
        delays = [int(l.split("ms=")[1].split()[0]) for l in self.wlog().splitlines() if "[chat] delay " in l]
        self.assertTrue(len(delays) == 3 and all(300 <= d <= 2000 for d in delays), delays)
        self.post("dee", "still typing when the boss speaks")
        self.post("eve", "me too, a longer line that would wait the longest")
        sent = time.monotonic()
        self.post("boss", "now please")
        seen = self.shown_times(["dee", "eve", "THE_BOSS"], 5)
        self.assertLess(seen["THE_BOSS"][0] - sent, 0.3 + 0.3, "the boss shows at the next poll")
        self.assertEqual(sorted(seen, key=lambda n: seen[n][1]), ["dee", "eve", "THE_BOSS"],
                         f"waiting lines go out before the boss, in arrival order {seen}")
        self.assertEqual(self.wlog().count("[chat] delay "), 5, "the boss line never waits")
        self.assertNotIn("Traceback", self.wlog())

    def test_mention_hover_fits_a_narrow_window(self):
        self.env.pop("SWARM_POLL_MS", None)
        self.env.pop("SWARM_HOVER_MS", None)
        self.start()
        wid = window_ids(self.x.display, "swarm: g")[0]
        subprocess.run(["xdotool", "windowsize", "--sync", wid, "600", "500"], env=dict(os.environ, DISPLAY=self.x.display),
                       timeout=10)
        self.post("boss", "ship the parser first and then " + "make it fast and keep it small " * 4)
        self.post("ada", "on it @THE_BOSS")
        self.wait_painted("shown ada: on it @THE_BOSS", 5, "mention row")
        im = self.shot(f"{self.root}/narrow.png")
        px, bands = im.load(), self.bands(im)
        gold = [(x, y) for x in range(150, 600) for y in range(*bands[1][:2]) if px[x, y] == (0xff, 0xd7, 0x5f)]
        self.move(sum(g[0] for g in gold) // len(gold), sum(g[1] for g in gold) // len(gold))
        wait_for(lambda: "[chat] hover kind=mention" in self.wlog(), 5, "mention hover")
        wait_for(lambda: "[chat] hover mapped" in self.wlog(), 5, "mention hover mapped")
        self.shot(str(Path(SHOT).with_name("swarm-hover-mention-narrow.png")))
        box = [l for l in self.wlog().splitlines() if "[chat] hover kind=mention" in l][-1].split(" box=")[1]
        self.assertLessEqual(int(box.split("x")[0]), 600 - 2 * 8, f"no wider than the chat text {box}")

    def test_chat_delay_off_shows_at_once(self):
        Path(self.env["SWARM_CONFIG"]).write_text(json.dumps({"chat_delay": False}))
        self.start(instant=False)
        wait_for(lambda: "[chat] ready" in self.wlog(), 10, "ready")
        sent = time.monotonic()
        for who in ("ada", "bix", "cog"):
            self.post(who, "right away")
        seen = self.shown_times(["ada", "bix", "cog"], 5)
        self.assertTrue(all(seen[n][0] - sent < 0.6 for n in seen) and len(seen) == 3, f"at once {seen}")
        self.assertNotIn("[chat] delay", self.wlog())

    def titles(self):
        out = []
        for wid in window_ids(self.x.display, "swarm"):
            r = subprocess.run(["xdotool", "getwindowname", wid], capture_output=True, text=True,
                               env=dict(os.environ, DISPLAY=self.x.display), timeout=10)
            out.append(r.stdout.strip())
        return out


SLOW_CLASSES = frozenset({
    "TestWindow", "TestWindowLife", "TestPortal", "TestChoiceDialog", "TestNamedBossWindow",
    "TestBrowseOwnBadge", "TestBadgeChoiceDialog", "TestOptionsLayout", "TestOptionsPlace", "TestRealOpen",
})

FAST_UNIT_CLASSES = frozenset({
    "TestHover", "TestEmotes", "TestSettings", "TestBadges", "TestCommand", "TestDesktopEntry",
    "TestEmotesCli", "TestChatSyntax", "TestAtHits", "TestDelay", "TestNameFont", "TestClock",
    "TestSpin", "TestReloadOrder",
})

PRIORITY_TESTS = {
    "TestPortal.test_browse_picks_the_avatar_in_the_portal_file_chooser": (0, 0),
    "TestWindow.test_reload_keeps_the_max_hours_deadline": (1, 0),
    "TestWindow.test_code_style_and_hover": (1, 2),
    "TestWindow.test_sticks_to_bottom_and_wheel_scrolls": (1, 3),
    "TestWindow.test_gif_posts_animate": (1, 4),
    "TestWindow.test_hot_reload_keeps_pid_geometry_history": (1, 5),
    "TestWindow.test_options_dialog": (1, 6),
    "TestWindow.test_agent_lines_trickle_in_order": (1, 7),
    "TestCli.test_wait_returns_at_once_while_a_boss_line_has_no_reply": (6, 0),
    "TestCli.test_watch_wakes_when_an_owner_crosses_the_limit": (6, 1),
    "TestCli.test_named_boss_reply_gate": (6, 2),
    "TestCli.test_read_wait_bounded": (6, 3),
    "TestUpdate.test_update_replaces_files_while_a_swarm_command_runs": (6, 4),
}

CLASS_PRIORITY = {
    "TestWindow": 2,
    "TestPortal": 3,
    "TestWindowLife": 4,
    "TestOptionsLayout": 5,
    "TestOptionsPlace": 5,
    "TestBrowseOwnBadge": 5,
    "TestBadgeChoiceDialog": 5,
    "TestChoiceDialog": 5,
    "TestNamedBossWindow": 5,
    "TestCli": 7,
    "TestUpdate": 7,
    "TestRealOpen": 7,
    "TestProtocol": 8,
    "TestMacOS": 8,
}


class _WorkerResult(unittest.TestResult):
    def __init__(self, stream=None, descriptions=True, verbosity=0):
        super().__init__(stream, descriptions, verbosity)
        self.records = []
        self._started = 0.0

    def startTest(self, test):
        super().startTest(test)
        self._started = time.monotonic()

    def _rec(self, test, status, detail=""):
        self.records.append((test.id(), status, detail, round(time.monotonic() - self._started, 4)))

    def addSuccess(self, test):
        super().addSuccess(test)
        self._rec(test, "ok")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._rec(test, "FAIL", self.failures[-1][1])

    def addError(self, test, err):
        super().addError(test, err)
        self._rec(test, "ERROR", self.errors[-1][1])

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._rec(test, "skipped", reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._rec(test, "expected_failure")

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._rec(test, "unexpected_success")


def _iter_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_cases(item)
        else:
            yield item


def _load_suite(names, patterns, fast):
    loader = unittest.defaultTestLoader
    if patterns:
        loader.testNamePatterns = [p if ("*" in p or "?" in p) else f"*{p}*" for p in patterns]
    mod = sys.modules[__name__]
    clean = [n.removeprefix(f"{__name__}.") for n in names]
    loaded = loader.loadTestsFromNames(clean, module=mod) if clean else loader.loadTestsFromModule(mod)
    if loader.errors:
        for err in loader.errors:
            print(err, file=sys.stderr)
        raise SystemExit(1)
    cases = list(_iter_cases(loaded))
    if fast:
        cases = [c for c in cases if c.__class__.__name__ not in SLOW_CLASSES]
    return cases


def _work_items(cases):
    prefix = f"{__name__}."
    fast_batches = {}
    items = []
    for case in cases:
        cls_name = case.__class__.__name__
        short_id = case.id().removeprefix(prefix)
        if cls_name in FAST_UNIT_CLASSES:
            fast_batches.setdefault(cls_name, []).append(short_id)
        else:
            prio = PRIORITY_TESTS.get(short_id, (CLASS_PRIORITY.get(cls_name, 8), 0))
            items.append(((*prio, short_id), [short_id]))
    for cls_name, batch in fast_batches.items():
        items.append(((9, -len(batch), cls_name), batch))
    items.sort(key=lambda entry: entry[0])
    return [batch for _, batch in items]


def _terminate_worker(proc):
    if proc.poll() is not None:
        return
    if swarmlib.WINDOWS:
        proc.terminate()
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        if swarmlib.WINDOWS:
            proc.kill()
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        proc.wait(timeout=3)


def _run_worker(cases, args):
    suite = unittest.TestSuite(cases)
    runner = unittest.TextTestRunner(stream=io.StringIO(), resultclass=_WorkerResult, verbosity=0,
                                     failfast=args.failfast, buffer=args.buffer)
    result = runner.run(suite)
    payload = {
        "tests_run": result.testsRun,
        "records": result.records,
        "failures": [[t.id(), tb] for t, tb in result.failures],
        "errors": [[t.id(), tb] for t, tb in result.errors],
        "skipped": [[t.id(), reason] for t, reason in result.skipped],
        "expected_failures": [[t.id(), tb] for t, tb in result.expectedFailures],
        "unexpected_successes": [t.id() for t in result.unexpectedSuccesses],
    }
    Path(args.worker_report).write_text(json.dumps(payload), encoding="utf-8")
    return 0 if result.wasSuccessful() else 1


def _run_serial(cases, verbosity, failfast, buffer):
    suite = unittest.TestSuite(cases)
    result = unittest.TextTestRunner(verbosity=verbosity, failfast=failfast, buffer=buffer).run(suite)
    return 0 if result.wasSuccessful() else 1


def _emit_record(rec, verbosity):
    test_id, status, detail, _ = rec
    if verbosity >= 2:
        short_name = test_id.rsplit(".", 1)[-1]
        if status == "skipped":
            label = f"skipped {detail!r}"
        elif status == "expected_failure":
            label = "expected failure"
        elif status == "unexpected_success":
            label = "unexpected success"
        else:
            label = status
        print(f"{short_name} ({test_id}) ... {label}", file=sys.stderr, flush=True)
    elif verbosity == 1:
        ch = {"ok": ".", "skipped": "s", "FAIL": "F", "ERROR": "E",
              "expected_failure": "x", "unexpected_success": "u"}[status]
        sys.stderr.write(ch)
        sys.stderr.flush()


def _run_parallel(items, jobs, verbosity, failfast, buffer):
    queue = list(items)
    running = []
    total_run = 0
    failures = []
    errors = []
    skipped = 0
    expected_failures = 0
    unexpected_successes = []
    stopping = False
    t0 = time.monotonic()
    script = str(Path(__file__).resolve())
    prev_term = None

    def _on_term(signum, frame):
        raise KeyboardInterrupt

    if not swarmlib.WINDOWS:
        prev_term = signal.signal(signal.SIGTERM, _on_term)

    try:
        while queue or running:
            while not stopping and queue and len(running) < jobs:
                batch = queue.pop(0)
                shot_dir = Path(tempfile.mkdtemp(prefix="swarm-shot-"))
                report_path = shot_dir / "report.json"
                log_path = shot_dir / "worker.log"
                env = dict(os.environ, SWARM_SHOT=str(shot_dir / "swarm-chat.png"))
                cmd = [sys.executable, script, "--serial", "--worker-report", str(report_path)]
                if failfast:
                    cmd.append("-f")
                if buffer:
                    cmd.append("-b")
                cmd.extend(batch)
                log_f = open(log_path, "w+b")
                preexec = functools.partial(_pdeathsig, os.getpid()) if sys.platform == "linux" else None
                proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log_f, stderr=subprocess.STDOUT,
                                        env=env, start_new_session=not swarmlib.WINDOWS, preexec_fn=preexec)
                running.append((proc, batch, shot_dir, report_path, log_path, log_f, time.monotonic() + 120))

            progressed = False
            still_running = []
            for entry in running:
                proc, batch, shot_dir, report_path, log_path, log_f, deadline = entry
                timed_out = proc.poll() is None and time.monotonic() >= deadline
                if timed_out:
                    _terminate_worker(proc)
                rc = proc.poll()
                if rc is None:
                    still_running.append(entry)
                    continue
                progressed = True
                log_f.close()
                log_text = log_path.read_text(encoding="utf-8", errors="replace").strip() if log_path.exists() else ""
                try:
                    data = json.loads(report_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    data = None
                if data and not timed_out and rc == int(bool(data["failures"] or data["errors"] or data["unexpected_successes"])):
                    total_run += data["tests_run"]
                    skipped += len(data["skipped"])
                    expected_failures += len(data["expected_failures"])
                    unexpected_successes.extend(data["unexpected_successes"])
                    for rec in data["records"]:
                        _emit_record(rec, verbosity)
                    for label, tb in data["failures"]:
                        if log_text and not buffer:
                            tb = f"{tb.rstrip()}\n[worker output]\n{log_text[-2000:]}\n"
                        failures.append(("FAIL", label, tb))
                    for label, tb in data["errors"]:
                        if log_text and not buffer:
                            tb = f"{tb.rstrip()}\n[worker output]\n{log_text[-2000:]}\n"
                        errors.append(("ERROR", label, tb))
                else:
                    label = ", ".join(batch)
                    tb = f"Worker exited with code {rc}\n{log_text[-3000:]}\n"
                    if timed_out:
                        tb = "Worker exceeded 120 seconds\n" + tb
                    _emit_record((label, "ERROR", tb, 0.0), verbosity)
                    errors.append(("ERROR", label, tb))
                for shot in shot_dir.glob("*.png"):
                    target = Path(SHOT) if shot.name == "swarm-chat.png" else Path(SHOT).with_name(shot.name)
                    shutil.copyfile(shot, target)
                shutil.rmtree(shot_dir, ignore_errors=True)
                if failfast and (failures or errors or unexpected_successes):
                    stopping = True
            running = still_running
            if stopping:
                queue.clear()
            if running and not progressed:
                time.sleep(0.02)
    finally:
        if prev_term is not None:
            signal.signal(signal.SIGTERM, prev_term)
        for proc, _, shot_dir, _, _, log_f, _ in running:
            _terminate_worker(proc)
            log_f.close()
            shutil.rmtree(shot_dir, ignore_errors=True)

    elapsed = time.monotonic() - t0
    if verbosity == 1 and total_run:
        print(file=sys.stderr)
    for kind, label, tb in failures + errors:
        print("=" * 70, file=sys.stderr)
        print(f"{kind}: {label}", file=sys.stderr)
        print("-" * 70, file=sys.stderr)
        print(tb.rstrip(), file=sys.stderr)
    for test_id in unexpected_successes:
        print("=" * 70, file=sys.stderr)
        print(f"FAIL: {test_id} (unexpected success)", file=sys.stderr)
    print("-" * 70, file=sys.stderr)
    noun = "test" if total_run == 1 else "tests"
    print(f"Ran {total_run} {noun} in {elapsed:.3f}s", file=sys.stderr)
    print(file=sys.stderr)
    ok = not failures and not errors and not unexpected_successes
    info = []
    if failures:
        info.append(f"failures={len(failures)}")
    if errors:
        info.append(f"errors={len(errors)}")
    if skipped:
        info.append(f"skipped={skipped}")
    if expected_failures:
        info.append(f"expected failures={expected_failures}")
    if unexpected_successes:
        info.append(f"unexpected successes={len(unexpected_successes)}")
    status = "OK" if ok else "FAILED"
    suffix = f" ({', '.join(info)})" if info else ""
    print(f"{status}{suffix}", file=sys.stderr)
    return 0 if ok else 1


def _default_jobs():
    if swarmlib.WINDOWS or swarmlib.MACOS:
        return 1
    return min(os.cpu_count() or 2, 2)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the swarm-chat test suite.")
    parser.add_argument("-j", "--jobs", type=int, default=None, help="parallel worker count")
    parser.add_argument("--serial", action="store_true", help="run serially in-process")
    parser.add_argument("--fast", action="store_true", help="skip slow GUI and desktop-opener tests")
    parser.add_argument("-v", "--verbose", action="count", default=0, help="verbose output")
    parser.add_argument("-q", "--quiet", action="store_true", help="quiet output")
    parser.add_argument("-f", "--failfast", action="store_true", help="stop on first failure")
    parser.add_argument("-b", "--buffer", action="store_true", help="buffer stdout and stderr")
    parser.add_argument("-k", action="append", default=[], help="filter tests by pattern")
    parser.add_argument("--worker-report", help=argparse.SUPPRESS)
    parser.add_argument("tests", nargs="*", help="optional test classes or methods")
    args = parser.parse_intermixed_args(argv)
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be >= 1")
    verbosity = 0 if args.quiet else (2 if args.verbose else 1)
    cases = _load_suite(args.tests, args.k, args.fast)
    if args.worker_report:
        return _run_worker(cases, args)
    jobs = 1 if args.serial else (args.jobs if args.jobs is not None else _default_jobs())
    items = _work_items(cases)
    if jobs <= 1 or len(items) <= 1:
        return _run_serial(cases, verbosity, args.failfast, args.buffer)
    return _run_parallel(items, min(jobs, len(items)), verbosity, args.failfast, args.buffer)


if __name__ == "__main__":
    raise SystemExit(main())
