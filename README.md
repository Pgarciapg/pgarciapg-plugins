# Pablo's Claude Code plugins

A small set of plugins I use with [Claude Code](https://code.claude.com/docs).

| Plugin | What it does |
| --- | --- |
| [hackathon](#hackathon) | Teams of agents pitch competing ideas with mockups, and you pick the winner |
| [page-checker](#page-checker) | Checks a single HTML file for design, accessibility and polish problems |
| [second-opinion](#second-opinion) | Has two other models try to prove Claude's work wrong before you rely on it |

## Install

In a Claude Code session, add the marketplace:

```
/plugin marketplace add Pgarciapg/pgarciapg-plugins
```

Then install the plugins you want:

```
/plugin install hackathon@pgarciapg-plugins
/plugin install page-checker@pgarciapg-plugins
/plugin install second-opinion@pgarciapg-plugins
```

All of them use Python 3.9 or later for their scripts. There are no Python packages to install.

## hackathon

Run a competitive hackathon as a dynamic workflow. Teams pitch with HTML mockups, one judge scores feasibility, another scores value, and you pick from a gallery before anything gets built.

```
/hackathon:hackathon <scope> [teams=2-4]
```

- **Modes:** Idea Sprint, Feature Sprint, Bug Bash, Polish Sprint and Refactor Race
- **If you choose to build:** each build gets its own git worktree and a second-model review, then the gallery shows the mockup next to a screenshot of what was built

A run starts several agents, so it uses more tokens than a normal session.

## page-checker

Check a report, mockup, HTML email or other **single, self-contained HTML file**.

```
/page-checker:page-checker report.html
```

It looks for leftover placeholder text, unsafe motion, tiny text, phone layout problems, missing labels, theme gaps and more. Then Claude goes through a short design checklist. Rules that are only taste, such as banning em dashes, are off unless you ask for them.

It is **not for React or Tailwind projects**. See the [page-checker README](plugins/page-checker/README.md) for the full list and options.

Thanks to marcelkargul on X for the audit idea and @charles.unemployed on TikTok for the checklist ideas.

## second-opinion

Check finished work or a plan before a step that is hard to undo.

```
/second-opinion:second-opinion the migration plan in PLAN.md
```

A fresh Claude reviewer checks the claims against live sources. OpenAI Codex, from a different company, reviews a redacted copy of the evidence. Claude then checks the serious findings and gives each claim one verdict: PASS, FAIL or INCOMPLETE.

It asks before it sends anything to OpenAI. The Codex part needs the [Codex CLI](https://developers.openai.com/codex/cli) and your own account. Without it, you get a one-model check. See the [second-opinion README](plugins/second-opinion/README.md) for what is sent and its limits.

## Retired plugins

I retired `codex-tools`, `design-team`, `domain-scout`, `mvp-builder`, `whiteboard` and `teach-session` in December 2026. They no longer get updates. The last versions are still in the [git history](https://github.com/Pgarciapg/pgarciapg-plugins/tree/8976242/plugins).

## License

[MIT](LICENSE)
