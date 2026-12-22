# second-opinion

Claude says the work is done. Before you rely on it, two other models try to prove it wrong.

- **A fresh Claude reviewer** checks the claims against live sources, such as your files, tests or connected tools.
- **OpenAI Codex** reviews a redacted copy of the evidence. It comes from a different company, so it can miss different things.

Then Claude checks the serious findings itself and gives each claim one verdict: PASS, FAIL or INCOMPLETE.

Use it before a step that is hard to undo. It is more than you need for everyday code review.

## Install

```
/plugin marketplace add Pgarciapg/pgarciapg-plugins
/plugin install second-opinion@pgarciapg-plugins
```

You need Python 3.9 or later. For the second model you also need the [Codex CLI](https://developers.openai.com/codex/cli), signed in to your own account. Without Codex you still get the Claude reviewer, and the report calls itself a one-model check.

## Use it

```
/second-opinion:second-opinion the migration plan in PLAN.md
```

## What gets sent to OpenAI

Claude shows you the file list and asks before anything is sent to Codex. What it sends goes through your own Codex account.

- Common emails, phone numbers, card numbers, US Social Security numbers and secrets are replaced with placeholders.
- Key files, links, files that are not plain text and files over 2 MB are left out.
- Names are **not** found automatically. Tell Claude which ones to hide.
- Before each send, the script confirms that Codex can read the pack but not your original files. If it cannot confirm that, it sends nothing.
- Codex uses its own default model unless you name one. It runs with your Codex config, apps, plugins and web search turned off.

No redactor catches everything. Look at the pack before you say yes.

Unredacted copies stay on your computer in `~/.second-opinion`. Delete a run folder when you are done with it.

## Limits

- The Claude reviewer cannot use Claude's file editing tools, and it is told to change nothing. It can still run shell commands and use your connected tools, so your normal permission prompts are the real safeguard.
- Two models can both be wrong.
- It uses tokens on both accounts, and the Codex part can take up to 15 minutes.
- Tested on macOS only.

## Tests

```
python3 -m unittest discover -s tests
```
