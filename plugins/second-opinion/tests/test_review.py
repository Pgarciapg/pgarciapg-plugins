"""Tests for building and sending the pack. A small stand-in replaces the real Codex command."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import review


GOOD = {"summary": "Fine", "claims_checked": [{"id": "C1", "verdict": "PASS", "note": "ok"}], "findings": []}
FAKE_CODEX = """#!{python}
import json, os, pathlib, sys, time
args, mode = sys.argv[1:], os.environ.get("FAKE_MODE", "")
if args[0] == "sandbox":
    path = pathlib.Path(args[-1])
    if mode == "old": sys.exit(2)
    if "raw" in path.parts and mode != "leaky": sys.exit(1)
    sys.stdout.write(path.read_text()); sys.exit(0)
pathlib.Path(os.environ["FAKE_CALL"]).write_text(json.dumps({{"args": args, "prompt": sys.stdin.read()}}))
print("model: test-model")
if mode == "crash": sys.exit(7)
if mode == "slow": time.sleep(20)
if mode == "edit": pathlib.Path("brief.md" if not "--cd" in args else args[args.index("--cd") + 1] + "/brief.md").write_text("changed")
pathlib.Path(args[args.index("-o") + 1]).write_text("oops" if mode == "junk" else os.environ["FAKE_ANSWER"])
"""


class Runs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.run_dir = self.base / "run"
        self.write("brief.md", "C1: it works. Ask ana@mail.test")

    def write(self, name, content):
        path = self.run_dir / "raw" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def call(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = review.main([args[0], str(self.run_dir), *args[1:]])
        return code, out.getvalue(), err.getvalue()

    def packed(self):
        pack = self.run_dir / "pack"
        return {str(path.relative_to(pack)) for path in pack.rglob("*") if path.is_file()}


class Prepare(Runs):
    def test_redacts_copies_and_keeps_originals(self):
        original = self.write("evidence/Bob notes.txt", "Bob said yes")
        code, out, err = self.call("prepare", "--hide", "bob")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual((self.run_dir / "pack/brief.md").read_text(), "C1: it works. Ask [email]")
        self.assertEqual((self.run_dir / "pack/evidence/[hidden] notes.txt").read_text(), "[hidden] said yes")
        self.assertEqual(original.read_text(), "Bob said yes")
        self.assertIn("Nothing has been sent yet", out)
        self.assertIn("1 email, 2 hidden", out)

    def test_leaves_out_unsafe_files_and_says_so(self):
        for name, content in (("evidence/.env", "A=1"), ("evidence/server.pem", "x"), ("evidence/pic.png", b"\x89PNG\xff"),
                              ("evidence/zero.txt", b"a\0b"), ("evidence/big.txt", "x" * (review.MAX_BYTES + 1))):
            self.write(name, content)
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "private.txt").write_text("private")
        (self.run_dir / "raw/evidence/link.txt").symlink_to(outside / "private.txt")
        (self.run_dir / "raw/evidence/folder").symlink_to(outside, target_is_directory=True)
        code, out, _ = self.call("prepare")
        self.assertEqual(code, 0)
        self.assertEqual(self.packed(), {"brief.md"})
        for name in (".env", "server.pem", "pic.png", "zero.txt", "big.txt", "link.txt", "folder"):
            self.assertIn(f"evidence/{name}:", out)

    def test_names_that_become_equal_do_not_overwrite(self):
        self.write("evidence/ann.txt", "one")
        self.write("evidence/bob.txt", "two")
        self.call("prepare", "--hide", "ann", "--hide", "bob")
        texts = {path.read_text() for path in (self.run_dir / "pack/evidence").iterdir()}
        self.assertEqual(texts, {"one", "two"})

    def test_needs_a_brief_and_a_fresh_folder(self):
        self.assertEqual(self.call("prepare")[0], 0)
        self.assertIn("already exists", self.call("prepare")[2])
        self.run_dir = self.base / "empty"
        code, _, err = self.call("prepare")
        self.assertEqual(code, 1)
        self.assertIn("missing", err)


@unittest.skipIf(os.name == "nt", "the stand-in needs a POSIX shell")
class Send(Runs):
    def setUp(self):
        super().setUp()
        tools = self.base / "bin"
        tools.mkdir()
        (tools / "codex").write_text(FAKE_CODEX.format(python=sys.executable))
        (tools / "codex").chmod(0o755)
        self.record = self.base / "call.json"
        self.env = {"PATH": str(tools), "FAKE_CALL": str(self.record), "FAKE_ANSWER": json.dumps(GOOD)}
        self.call("prepare")

    def send(self, *args, **env):
        with patch.dict(os.environ, {**self.env, **env}):
            return self.call("send", *args)

    def test_sends_with_limits_on(self):
        code, out, err = self.send("--model", "some-model")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Model: test-model", out)
        self.assertIn("Claims checked: 1. Findings: 0.", out)
        sent = json.loads(self.record.read_text())
        self.assertIn("Try to prove them wrong", sent["prompt"])
        for value in ("--ignore-user-config", "--ephemeral", "some-model", 'web_search="disabled"', *review.ISOLATION):
            self.assertIn(value, sent["args"])

    def test_sends_nothing_when_it_should_not(self):
        cases = (("leaky", "could not confirm"), ("old", "could not confirm"))
        for mode, message in cases:
            with self.subTest(mode=mode):
                code, _, err = self.send(FAKE_MODE=mode)
                self.assertEqual(code, 1)
                self.assertIn(message, err)
                self.assertFalse(self.record.exists())
        self.assertIn("not found", self.send(PATH=str(self.base))[2])
        (self.run_dir / "pack/added.txt").write_text("new")
        self.assertIn("changed after prepare", self.send()[2])
        self.assertFalse(self.record.exists())

    def test_bad_endings_are_not_reported_as_reviews(self):
        empty = json.dumps({**GOOD, "claims_checked": []})
        for env, message in (({"FAKE_MODE": "crash"}, "exit code 7"), ({"FAKE_MODE": "junk"}, "without a usable"),
                             ({"FAKE_ANSWER": empty}, "without a usable"), ({"FAKE_MODE": "edit"}, "do not trust")):
            with self.subTest(message=message, env=env.get("FAKE_MODE")):
                (self.run_dir / "review.json").unlink(missing_ok=True)
                code, out, err = self.send(**env)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(message, err)

    def test_time_limit(self):
        with patch.dict(os.environ, {**self.env, "FAKE_MODE": "slow"}), self.assertRaises(review.Stop) as stopped:
            review.send(self.run_dir, minutes=0.02)
        self.assertIn("did not finish", str(stopped.exception))


if __name__ == "__main__":
    unittest.main()
