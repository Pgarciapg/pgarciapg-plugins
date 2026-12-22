---
name: second-opinion
description: Have two other models try to prove finished work or a plan wrong before the user relies on it. A fresh Claude reviewer checks live sources and OpenAI Codex reviews a redacted evidence pack. Use when the user asks for a second opinion, a two-model check or an independent check, especially before a step that is hard to undo. Not for routine code review.
argument-hint: "[what to check]"
---

# Second opinion

Request: $ARGUMENTS

You, or an earlier session, made claims: a change worked, a draft is true, a plan is safe. Two other models now try to prove them wrong. The Claude reviewer can check live sources. Codex comes from another company and sees only the evidence you pack.

This skill only reviews. Do not fix, send, publish or change anything during it.

If it is not clear what to check, ask.

## 1. Write down the claims

Make a new run folder with `mkdir -p ~/.second-opinion && mktemp -d ~/.second-opinion/run-XXXXXX`. If you cannot write there, ask the user for access or for another folder inside their home folder. Do not use `/tmp` or a scratch folder inside it: Codex can read those, so the script will refuse to send. Below, RUN is that folder.

Write `RUN/raw/brief.md`:

- **Context:** what was asked and what was done, in a few sentences.
- **Claims:** C1, C2 and so on. One fact each, in the words the user will rely on. Include unstated ones, such as "nothing else changed".
- **Choices:** D1, D2 and so on. Decisions that were made but not asked for, with the reason.
- **What would prove each one:** decide this now, before any results.
- **Where to look:** the live source for each claim.

Copy the evidence into `RUN/raw/evidence/`: diffs, test output, plans, drafts, saved readings. Include raw results, not only summaries. Use full text, because gaps cause false alarms. Give every file its own name. Never add key files.

Stop work on the thing being reviewed until both reviews are back.

## 2. Build the pack and get permission

Run this once. It sends nothing. Use `--hide` for each name of a person, client or project that should stay private.

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/review.py" prepare RUN --hide "Name"
```

Read the files in `RUN/pack`. The redactor finds common patterns, not every private detail. If something private is left, start a new run folder with more `--hide` values.

Tell the user which files will go to OpenAI through their Codex account, what was redacted and what was left out. **Ask before you send.** Skip the question only if the user already approved sending this content.

If the user says no, or Codex is not installed, run the Claude reviewer alone and call the result a **one-model check**.

## 3. Run both reviews at the same time

- **Claude:** start the `second-opinion:skeptic` agent in the background. Pick a different Claude model from this session's if you can. Give it the path to `RUN/raw/brief.md` and the evidence folder, and nothing about what you expect it to find.
- **Codex:** run this in the background. It can take up to 15 minutes. It only runs if it can confirm that Codex cannot read outside the pack.

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/review.py" send RUN
```

Add `--model NAME` only if the user asks for a certain Codex model. If the script stops with an error, report it. Do not work around it or call Codex another way.

## 4. Settle it yourself

A finding is a lead, not a fact. Check every Critical or High finding, and every disagreement, against the source. A problem only one reviewer raised still counts if your check confirms it. If the source changed during the review, check it again.

- **PASS:** you have proof.
- **FAIL:** you saw a contradiction.
- **INCOMPLETE:** there is not enough proof. Never round this up to PASS.

## 5. Report

Start with whether it is safe to go ahead. Then show one table:

| Claim | Claude | Codex | My check | Verdict |

List each FAIL and INCOMPLETE with its smallest fix. Name the models that really ran; the script prints the Codex one. Say what nobody could check. Tell the user where the run folder is and that `RUN/raw` holds unredacted copies they may want to delete.

Wait for the user before fixing anything. After fixes, a second round should cover only what changed. If the same problem survives two rounds, stop and ask the user to decide.
