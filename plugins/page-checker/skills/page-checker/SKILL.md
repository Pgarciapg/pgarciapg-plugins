---
name: page-checker
description: Check a single, self-contained HTML file for design, accessibility and polish problems. Use when the user asks to check, audit, review or polish a standalone HTML page, report, mockup or HTML email. Not for React, Tailwind or other projects that need a build step.
argument-hint: "<file.html> [style rules to turn on]"
---

# Page checker

Request: $ARGUMENTS

Check one HTML file in two passes: a script for what can be measured, then a short checklist for what needs judgment.

## Is this the right file?

This only works on a **single, self-contained HTML file**, with its CSS in `<style>` blocks or inline styles. The script reads the file as text. It does not open a browser, run JavaScript or follow linked local files.

Look at the file first. Stop and tell the user this tool is the wrong fit if:

- it is React, Vue, Svelte or another source file that needs a build step
- it is styled with Tailwind classes, including the Tailwind CDN script
- it is a mostly empty page that JavaScript fills in

If the page links to a local stylesheet, say that those styles will not be checked, so a clean result would mean little. Offer to check a copy with the CSS inlined.

If the user did not name a file, ask which one.

## Pass 1: run the script

It needs Python 3.9 or later and nothing else.

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/audit.py" "<file.html>"
```

For an HTML email, add `--profile email`. It skips the theme and motion checks.

These style rules are matters of taste, so they are **off by default**. Turn one on only when the user or their project instructions ask for it:

| Option | What it does |
| --- | --- |
| `--no-em-dashes` | Fails on em dashes in visible text |
| `--no-sparkles` | Fails on sparkle and starburst icons |
| `--max-raw-colors N` | Fails when more than N colors are written outside CSS variables |
| `--strict-placeholders` | Also treats "acme" and "example.com" as leftover placeholders |

How to read the result:

- **FAIL**: fix it.
- **WARN**: look at the line. It may be fine.
- **INFO**: a fact worth knowing, not a problem.
- **SKIP**: the check did not run. Never report it as passed.
- Exit code 0 means no FAIL, 1 means at least one FAIL, 2 means the file or options could not be read.

Open the reported lines before you repeat a finding. The script matches patterns, so it can be wrong.

## Pass 2: use the checklist

Read [references/checklist.md](references/checklist.md) and go through the page. Report only what you can point to in the file. If you have not seen the page rendered, say so, and do not claim anything about how it looks.

Checklist items are suggestions. The user's brand and design system win.

## Report

1. Start with the verdict in one line.
2. List problems in the order to fix them. Give the line, what is wrong and the smallest fix.
3. Put checklist suggestions in a separate, shorter list.
4. Say what was skipped or could not be checked.

Do not edit the page unless the user asked for fixes. After making fixes, run the script again and report the new result.
