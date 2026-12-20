# claude-code-session-viewer verification map

The maintained source for verifying what a user of claude-code-session-viewer sees. Read this index before driving, then use the matching feature file as the recipe. Commands assume the repository root as working directory and `V=.claude/skills/verify-session-viewer/scripts/verify.py`.

## Baseline preconditions

- `python3 -B $V doctor` prints `READY`.
- A fresh run: `RUN=$(python3 -B $V new-run)`. Its isolated HOME holds only the fixture session `00000000-0000-4000-8000-000000000001` ("Sample session", 4 messages in the TOC, 1 long collapsed Claude message, 5 tool calls, 1 thinking block, 1 subagent thread, 9 system rows).
- A page rendered by the CLI: `python3 -B $V cli $RUN -- --lang en render 00000000 --out $RUN/out/en.html`. Pages for features that need other flags are rendered in the feature's own recipe.
- Never drive a page you did not render in this run, and never run the CLI without `cli` (it isolates HOME and BROWSER).

## Driving conventions

- CLI actions: `python3 -B $V cli $RUN -- <render_session.py args>`. Each `drive` starts from a freshly loaded page with an empty Chrome profile (no saved `localStorage`).
- Page actions: `python3 -B $V drive $RUN <page> [--viewport WxH] [--dark] STEP...` with `click:`, `expect:`, `eval:`, `shot:`, `wait:` steps.
- Change state only with `click:`. Use `eval:` and `expect:` to read state.
- Prefer ids (`#btn-tools`) and `aria-pressed` / `aria-expanded` over text, which changes with `--lang`.
- Desktop layout: `--viewport 1280x900`. Phone layout: `--viewport 500x1000` (CSS breakpoint 860 px).

## Proof and skip reporting

- CLI proof: the command, stdout, stderr and exit code (all in `$RUN/evidence/log.jsonl`), plus the file it wrote.
- Page proof: an `expect` and a `shot` before the click and after it, and the side effect (`aria-pressed`, `localStorage`, a downloaded file).
- Record the feature file and sub-feature ID with every artifact you report.
- If a precondition cannot be met, report the attempted command and the unmet precondition. Do not report an entry point as verified through a different one.

## Feature entry contract

Each feature file has an H1 title, one paragraph on the user-visible behavior, then exactly four H2 sections in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with verify.py` (starting with `Preconditions:`), `Gotchas`.

## Features

- [Render a session to HTML](./cli-render.md) covers `render` with its flags, languages, overwrite protection and errors.
- [List sessions and open a page](./cli-list-and-open.md) covers `list` and the safety checks of `open`.
- [Show or hide tools, thinking and system rows](./page-show-hide.md) covers the three toolbar toggles.
- [Fold long messages](./page-folding.md) covers the per-message fold button, the summary, and expand/collapse all.
- [Table of contents](./page-toc.md) covers the sidebar on wide screens, the overlay on phones, and its saved state.
- [Download and copy the page](./page-download-copy.md) covers the two export buttons.
