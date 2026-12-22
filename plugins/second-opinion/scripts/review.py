#!/usr/bin/env python3
"""Prepare a redacted evidence pack, then have OpenAI Codex review it.

review.py prepare RUN [--hide TEXT]...   copy RUN/raw to RUN/pack with redaction; sends nothing
review.py send RUN [--model NAME]        send RUN/pack to Codex; writes RUN/review.json

RUN/raw must contain brief.md. Put everything else in RUN/raw/evidence/.
"""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from redact import redact


HERE = Path(__file__).resolve().parent
MAX_BYTES = 2_000_000
KEY_FILES = re.compile(
    r"^(?:\.env(?:\..*)?|\.netrc|\.npmrc|\.pypirc|auth\.json|credentials(?:\..*)?|id_(?:rsa|dsa|ecdsa|ed25519)"
    r"|.*\.(?:pem|key|p12|pfx|jks|keystore))$", re.I,
)
# Codex may read the pack and basic system files, and nothing else.
ISOLATION = (
    'default_permissions="second_opinion"',
    'permissions.second_opinion.filesystem={":minimal"="read",":workspace_roots"={"."="read"}}',
)
QUIET = (
    "features.apps=false", "features.plugins=false", "features.memories=false",
    "features.multi_agent=false", 'web_search="disabled"', "project_doc_max_bytes=0",
    'model_reasoning_effort="high"',
)


class Stop(Exception):
    """A problem to show to the user, without a traceback."""


def settings(values):
    return [part for value in values for part in ("-c", value)]


def digest(folder):
    """Fingerprint every path and byte, so any change after approval is noticed."""
    total = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        kind = b"link" if path.is_symlink() else b"file" if path.is_file() else b"dir"
        content = path.read_bytes() if kind == b"file" else b""
        for part in (str(path.relative_to(folder)).encode(), kind, content):
            total.update(len(part).to_bytes(8, "big") + part)
    return total.hexdigest()


def prepare(run, hidden=()):
    raw, pack = run / "raw", run / "pack"
    if not (raw / "brief.md").is_file():
        raise Stop(f"missing {raw / 'brief.md'}")
    if pack.exists():
        raise Stop(f"{pack} already exists. Start a new run folder instead of reusing one.")
    pack.mkdir()
    counts, sent, left_out = Counter(), [], []
    for folder, folders, names in os.walk(raw):
        for name in [name for name in folders if (Path(folder) / name).is_symlink()]:
            left_out.append((str((Path(folder) / name).relative_to(raw)), "link"))
        for name in names:
            source = Path(folder) / name
            relative = source.relative_to(raw)
            reason = None
            if source.is_symlink():
                reason = "link"
            elif KEY_FILES.match(name):
                reason = "looks like a key file"
            elif not source.is_file():
                reason = "not a regular file"
            elif source.stat().st_size > MAX_BYTES:
                reason = "larger than 2 MB"
            else:
                data = source.read_bytes()
                try:
                    text = data.decode("utf-8-sig")
                except UnicodeDecodeError:
                    reason = "not UTF-8 text"
                else:
                    if "\0" in text:
                        reason = "not plain text"
            if reason:
                left_out.append((str(relative), reason))
                continue
            clean, found = redact(text, hidden)
            parts = [redact(part, hidden) for part in relative.parts]
            target = pack.joinpath(*(part for part, _ in parts))
            for _, more in parts:
                found.update(more)
            number = 2
            while target.exists():
                target = target.with_name(f"{number}-{target.name}")
                number += 1
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(clean, encoding="utf-8")
            counts.update(found)
            sent.append((str(target.relative_to(pack)), len(clean.encode()), sum(found.values())))
    if not (pack / "brief.md").is_file():
        raise Stop("brief.md could not be packed. It must be UTF-8 text under 2 MB.")
    (run / "pack.sha256").write_text(digest(pack), encoding="utf-8")
    print("Nothing has been sent yet. Ready to send:")
    for name, size, changes in sorted(sent):
        print(f"  {name} ({size} bytes, {changes} redactions)")
    if left_out:
        print("Left out:")
        for name, reason in sorted(left_out):
            print(f"  {name}: {reason}")
    print("Redacted: " + (", ".join(f"{count} {kind}" for kind, count in sorted(counts.items())) or "nothing"))
    print("The redactor finds common patterns only. Read the pack for names and other private details.")


def check_isolation(codex, run, pack):
    """Prove that Codex can read the pack and cannot read the original files."""
    def readable(path):
        done = subprocess.run(
            [codex, "sandbox", *settings(ISOLATION), "--", "/bin/cat", str(path)], cwd=pack,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30,
        )
        return done.returncode == 0 and path.read_bytes() in done.stdout

    try:
        if readable(pack / "brief.md") and not readable(run / "raw" / "brief.md"):
            return
    except (OSError, subprocess.SubprocessError):
        pass
    raise Stop("could not confirm that Codex is limited to the pack, so nothing was sent. "
               "Update Codex. Keep the run folder in your home folder, not in a shared temporary folder.")


def check_answer(path):
    try:
        answer = json.loads(path.read_text(encoding="utf-8"))
        findings, claims = answer["findings"], answer["claims_checked"]
        if isinstance(findings, list) and isinstance(claims, list) and claims:
            return answer
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise Stop("Codex finished without a usable review")


def send(run, model=None, minutes=15):
    run = run.resolve()
    pack, answer, log = run / "pack", run / "review.json", run / "codex.log"
    if not (run / "pack.sha256").is_file():
        raise Stop("run prepare first")
    approved = (run / "pack.sha256").read_text(encoding="utf-8")
    if digest(pack) != approved:
        raise Stop("the pack changed after prepare, so nothing was sent. Prepare a new run folder.")
    if answer.exists():
        raise Stop(f"{answer} already exists. Start a new run folder.")
    codex = shutil.which("codex")
    if not codex:
        raise Stop("the codex command was not found. Install Codex and sign in, or use the Claude reviewer alone.")
    check_isolation(codex, run, pack)
    command = [
        codex, "exec", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "--ephemeral",
        "--color", "never", "--cd", str(pack), *settings(ISOLATION + QUIET),
        "--output-schema", str(HERE / "review.schema.json"), "-o", str(answer),
    ]
    if model:
        command += ["--model", model]
    prompt = (HERE / "review-prompt.md").read_text(encoding="utf-8")
    with log.open("w", encoding="utf-8") as output:
        try:
            done = subprocess.run([*command, "-"], input=prompt, text=True, encoding="utf-8",
                                  stdout=output, stderr=subprocess.STDOUT, timeout=minutes * 60)
        except subprocess.TimeoutExpired:
            raise Stop(f"Codex did not finish in {minutes} minutes. See {log}") from None
    if done.returncode:
        raise Stop(f"Codex stopped with exit code {done.returncode}. See {log}")
    if digest(pack) != approved:
        raise Stop("the pack changed during the review, so do not trust this result")
    review = check_answer(answer)
    used = re.search(r"^model: *(\S+)", log.read_text(encoding="utf-8", errors="replace"), re.M)
    print(f"Model: {used[1] if used else 'not reported'}")
    print(f"Claims checked: {len(review['claims_checked'])}. Findings: {len(review['findings'])}.")
    print(f"Review: {answer}")


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("prepare", help="build the redacted pack; sends nothing")
    first.add_argument("run", type=Path)
    first.add_argument("--hide", action="append", default=[], metavar="TEXT",
                       help="also replace this name or phrase; repeat for more")
    second = commands.add_parser("send", help="send the pack to Codex")
    second.add_argument("run", type=Path)
    second.add_argument("--model", help="Codex model to use (default: Codex's own default)")
    second.add_argument("--minutes", type=positive, default=15, help="time limit (default: 15)")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.run, args.hide)
        else:
            send(args.run, args.model, args.minutes)
    except Stop as problem:
        print(f"second-opinion: {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
