---
name: verify-session-viewer
description: Prove a change to claude-code-session-viewer works the way a user sees it - run the render_session.py CLI (list / render / open) against the test fixture with an isolated HOME, then drive the generated HTML page in headless Chrome (click toolbar buttons, fold messages, toggle the TOC, download, dark mode, phone layout) and keep screenshots and a JSON log as evidence. Use after changing anything under skills/claude-code-session-viewer/ (render.py, transcript.py, assets/app.js, style.css, page.html, messages), or when asked to show that the exported page behaves correctly.
---

# Verify claude-code-session-viewer

The product has two surfaces:

1. **CLI** `skills/claude-code-session-viewer/scripts/render_session.py` with `list`, `render`, `open` (primary entry: `render`).
2. **The generated HTML page** - a single file with a toolbar, a TOC sidebar and chat bubbles, driven by `skills/claude-code-session-viewer/scripts/ccsv/assets/app.js`.

Unit tests (`python3 -B -m unittest discover -s tests`) check the Python side. They do not run the page's JavaScript or CSS. This skill does: it renders a real page and clicks it in a real browser.

All commands below run from the repository root. The helper is `.claude/skills/verify-session-viewer/scripts/verify.py` (standard library only, Python 3.9+, needs Google Chrome or Chromium).

```bash
V=.claude/skills/verify-session-viewer/scripts/verify.py
```

## Launch

There is no server. "Launch" is: make a run directory, then render a page into it.

```bash
RUN=$(python3 -B $V new-run)                 # prints the run directory; keep it in $RUN
python3 -B $V cli $RUN -- --lang en render 00000000 --out $RUN/out/en.html
```

- `new-run` creates `$TMPDIR/ccsv-verify/<timestamp>-<rand>/` (override the root with `CCSV_VERIFY_ROOT`) holding:
  - `home/` - an isolated `HOME` with a copy of `tests/fixtures/00000000-0000-4000-8000-000000000001.jsonl` (and its `subagents/`) under `home/.claude/projects/-verify-fixture-project/`. The CLI never sees the user's real sessions.
  - `out/` - pages you render. `evidence/` - screenshots, downloads, `log.jsonl`. `scratch/` - Chrome profiles, the CLI's working directory.
- `cli RUN -- <args>` runs `python3 -B render_session.py <args>` with `HOME=$RUN/home`, prints stdout/stderr, exits with the script's code, and appends the call to `evidence/log.jsonl`. It also sets `BROWSER` so that `open` prints `VERIFY-BROWSER-OPEN <url>` instead of starting the user's browser.
- Ready means: `render` exits 0 and prints `Wrote: <path>`. Always pass `--out` with an absolute path inside `$RUN/out/` (a relative one resolves against `$RUN/scratch`, and without `--out` the page goes to `$RUN/home/Downloads/claude-code-sessions/`, which cleanup deletes).
- When the fixture lacks the case you changed, write a JSONL of your own into `$RUN/home/.claude/projects/-verify-fixture-project/` and render it by path. `docs/make_screenshots.py` shows how to build records (`demo_session`, `subagent_session`).

Several runs can go on side by side: each has its own directory, HOME and Chrome profile, and each Chrome picks a free DevTools port.

## Doctor

```bash
python3 -B $V doctor
```

Read-only. Prints Python version, repo path, whether `render_session.py --help` runs, whether the fixture exists, which Chrome it found, the HEAD commit, and the runs root; ends with `READY` or `NOT READY` plus reasons (exit 1). Run it first, and again whenever a step behaves oddly. Set `CHROME=/path/to/chrome` if Chrome is not found.

## Drive

```bash
python3 -B $V drive $RUN $RUN/out/en.html [--viewport 1280x900] [--dark] STEP...
```

Starts a fresh headless Chrome (own profile under `$RUN/scratch`, killed when the command ends), opens the page as `file://`, waits for load, then runs the steps in order. Each step prints one JSON line. Steps:

| Step | Does |
|---|---|
| `click:<css selector>` | scrolls the element into view and sends a real mouse press/release at its centre (fails if nothing matches or it has zero size, i.e. hidden) |
| `expect:<js expression>` | fails the drive (exit 1) unless the expression is truthy |
| `eval:<js expression>` | prints the value (returned by value, so return plain data) |
| `shot:<name>` | saves `evidence/<name>.png` of the viewport |
| `wait:<ms>` | sleeps |

- Exit 0 only when every `expect` held and the page threw no uncaught JavaScript error. Uncaught errors are printed as `page_errors`.
- `--viewport` at 860 px wide or less gets the phone layout (CSS breakpoint `max-width: 860px`); mobile emulation is turned on there too.
- `--dark` emulates `prefers-color-scheme: dark`.
- Downloads land in `evidence/downloads/`.
- `eval`/`expect` run through the DevTools protocol, so the page's Content-Security-Policy does not block them. Use them to read state, never to change it: changes go through `click`, like a user.

Stable handles in the page (from `skills/claude-code-session-viewer/scripts/ccsv/assets/page.html` and `skills/claude-code-session-viewer/scripts/ccsv/render.py`):

- Toolbar buttons: `#btn-toc`, `#btn-expand`, `#btn-collapse`, `#btn-tools`, `#btn-thinking`, `#btn-system`, `#btn-copy`, `#btn-download`. Toggle buttons carry `aria-pressed` (`"true"` = shown).
- Body classes set by the toggles: `hide-tools`, `hide-thinking`, `hide-system`, `toc-off` (wide), `toc-open` (narrow).
- Messages: `article.msg` with `.msg.user` / `.msg.assistant` (inside a subagent thread `.msg.request` for the calling agent and `.msg.assistant.subagent`), `id` used by TOC links, `.msg.long` and `.msg.collapsed`; fold button `.fold-btn` (`aria-expanded`), summary `.msg-summary`.
- Tool calls `details.tool` (`.tool-name`, `.tool-title`), subagent thread `.subagent` / `.subthread`, thinking `.thinking`, system rows `.sys`.
- TOC `nav.toc a` (the one in view gets `.active`), session facts `.facts`, toast `#toast`.
- Data block `script#ccsv-data` (JSON with `filename` and the UI messages).

Visibility check: `!!el.offsetParent` is false for elements hidden by `display:none` on them or an ancestor.

## Evidence

Everything lands in `$RUN/evidence/`:

- `log.jsonl` - one line per `cli` call (args, exit code, stdout, stderr) and per `drive` (page, viewport, every step result, page error count).
- `*.png` from `shot:` steps, `downloads/` from the download button.

Proof standards:

- Drive the real path: render with the CLI, click the button. Do not toggle classes with `eval`, and do not hand-edit the generated HTML (unlike `docs/make_screenshots.py`, which does so to stage screenshots).
- Capture the state before and after the action: a `shot` + `expect` before the click and after it.
- Check the side effect, not only the screen: the file `render` wrote, the downloaded file in `evidence/downloads/`, `aria-pressed`, `localStorage` (`ccsv:toc`).
- A change to wording or layout: render both `--lang en` and `--lang ja`, and shoot both the desktop (`1280x900`) and phone (`500x1000 --dark`) layouts.
- Report the run directory path and the files in it as the proof.

## Cleanup

```bash
python3 -B $V cleanup $RUN
```

Kills only the Chrome process groups this run started (pids recorded in `$RUN/run.json`; `drive` normally kills its own already), and deletes `$RUN/scratch` and `$RUN/home`. It keeps `$RUN/evidence/` and `$RUN/out/`. Never kill Chrome by name: the user's own Chrome is running too. The OS may purge `$TMPDIR` after some days; copy evidence elsewhere if it must last.

## Feature map

Recipes per user-facing feature: [features/README.md](features/README.md). A proof that drives only one entry point is incomplete when the map lists others. Keep the map in step with the app (`/pstack-aq:maintain-verification-skill`).
