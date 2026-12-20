# Render a session to HTML

A user turns a session transcript into one standalone HTML page, in English or Japanese, optionally leaving out tool calls, thinking or subagent conversations. The script refuses to overwrite a file it did not generate.

## Sub-features

- `render-default` renders the session with everything included and prints the output path, source, stats and a privacy note.
- `render-lang` renders English (`--lang en`) or Japanese (`--lang ja`) UI text.
- `render-no-tools` leaves out every tool call (and the subagent threads inside them).
- `render-no-thinking` leaves out thinking blocks.
- `render-no-subagents` leaves out subagent threads but keeps the tool calls.
- `render-overwrite-guard` re-renders over its own page but refuses a foreign file.
- `render-not-found` reports an unknown session id.

## How to get to it (user POV)

- Run `render_session.py render <session-id-prefix | path.jsonl> [--lang en|ja] [--out file-or-dir] [--no-tools] [--no-thinking] [--no-subagents]`.
- Through the claude-code-session-viewer skill, which runs the same command (`skills/claude-code-session-viewer/SKILL.md`).

## Driving it with verify.py

Preconditions:

- A fresh `$RUN` from `new-run`.

- **Default.** Run `python3 -B $V cli $RUN -- --lang en render 00000000 --out $RUN/out/en.html`. Exit 0; stdout starts with `Wrote: <path>`, then `Source session:` under `$RUN/home/.claude/projects/`, then `Messages: 4 / Size: <n> KB`, then the privacy note. The file exists.
- **Content counts.** Run `python3 -B $V drive $RUN $RUN/out/en.html 'expect:document.querySelectorAll("details.tool").length===5 && document.querySelectorAll(".thinking").length===1 && document.querySelectorAll(".subagent").length===1 && document.querySelectorAll(".sys").length===9'`. Exit 0.
- **Japanese.** Run `python3 -B $V cli $RUN -- --lang ja render 00000000 --out $RUN/out/ja.html`. stdout starts with `出力しました:`. Then `drive ... $RUN/out/ja.html 'expect:document.documentElement.lang==="ja"' 'shot:render-ja'`; the screenshot shows Japanese toolbar labels.
- **Flags.** Render with `--no-tools`, `--no-thinking`, `--no-subagents` into separate files. Expected counts (tool / thinking / subagent / sys): `--no-tools` 0 / 1 / 0 / 9, `--no-thinking` 5 / 0 / 1 / 9, `--no-subagents` 5 / 1 / 0 / 9.
- **Overwrite guard.** Re-run the default render to the same `--out`: exit 0. Then `printf '<html>x</html>' > $RUN/out/fake.html` and render with `--out $RUN/out/fake.html`: exit 1, stderr starts `Not overwriting`, and the file still holds `<html>x</html>`.
- **Not found.** `render nosuch --out $RUN/out/x.html`: exit 1, `Session not found: nosuch`, no `x.html`.

## Gotchas

- Without `--out`, output goes to `$RUN/home/Downloads/claude-code-sessions/`, which `cleanup` deletes. Always pass an absolute `--out` under `$RUN/out/`.
- `--lang` decides only the UI text. Without it, the OS language decides; pass it explicitly so output is reproducible.
- `--no-tools` also removes subagent threads, because they live inside the Agent tool call. Session facts, the conversation and system rows stay.
- Never pass `--force` in a proof: it is for people, and the skill tells Claude never to use it.
- The toolbar still shows the Tools / Thinking buttons when the content was left out; that is current behavior, not a failure.
