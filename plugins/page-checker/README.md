# page-checker

Checks a **single, self-contained HTML file**: a report, a landing page mockup, an HTML email or a page an AI just made for you.

It is **not for React, Tailwind or any project that needs a build step**. It reads one file as text. It does not open a browser, run JavaScript or follow linked local stylesheets.

## Install

```
/plugin marketplace add Pgarciapg/pgarciapg-plugins
/plugin install page-checker@pgarciapg-plugins
```

## Use it

Ask Claude to check a page, or run:

```
/page-checker:page-checker report.html
```

Claude runs a script for what can be measured, then goes through a short design checklist for what needs judgment.

You can also run the script by itself from this folder. It needs Python 3.9 or later and has no other dependencies.

```
python3 scripts/audit.py report.html
python3 scripts/audit.py report.html --json
python3 scripts/audit.py newsletter.html --profile email
```

It exits with 0 when nothing fails, 1 when something fails and 2 when it cannot read the file or options.

## What it checks

- **Can fail the page:** leftover placeholder text, and animation with no reduced-motion fallback
- **Warnings:** colors written outside CSS variables, gaps between light and dark themes, tiny text, phone layout problems, mismatched icon strokes, numbers that will not line up, requests to other sites, and images or controls with no name
- **For information:** how many font sizes the page uses, and a missing page title or language

A clean result does not prove the page looks good or is fully accessible. Still open it and try it.

## Optional style rules

These are taste, not errors, so they are off by default.

| Option | What it does |
| --- | --- |
| `--no-em-dashes` | Fails on em dashes in visible text |
| `--no-sparkles` | Fails on sparkle and starburst icons |
| `--max-raw-colors N` | Fails when more than N colors are written outside CSS variables |
| `--strict-placeholders` | Also treats "acme" and "example.com" as leftover placeholders |

With Claude, just say it: "check report.html, and no em dashes."

## Tests

```
python3 -m unittest discover -s tests
```

## Credits

- The idea of auditing a page with a script came from marcelkargul on X.
- The checklist ideas came from @charles.unemployed on TikTok.

The code and wording here are my own. Neither person is affiliated with this plugin.
