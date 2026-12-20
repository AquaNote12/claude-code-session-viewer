# Show or hide tools, thinking and system rows

On the page, a user hides or shows tool calls, Claude's thinking and system rows (commands, compaction, mode changes, errors) with three toolbar toggles. Hidden content stays in the file.

## Sub-features

- `toggle-tools` hides and shows every `details.tool`, including those inside subagent threads.
- `toggle-thinking` hides and shows `.thinking` blocks.
- `toggle-system` hides and shows `.sys` rows.
- `toggle-state` reflects the state in `aria-pressed` (`"true"` = shown).

## How to get to it (user POV)

- Click `Tools`, `Thinking` or `System` in the toolbar (`ツール` / `思考` / `システム` in Japanese).

## Driving it with verify.py

Preconditions:

- `$RUN/out/en.html` rendered from the fixture with no flags.

- **Make tools visible first.** The fixture's tool calls and thinking sit inside the long collapsed Claude message, so expand it: `click:#btn-expand`, then `expect:[...document.querySelectorAll("details.tool")].filter(e=>e.offsetParent).length===5`, `shot:show-hide-01-before`.
- **Hide tools.** `click:#btn-tools`, then `expect:document.getElementById("btn-tools").getAttribute("aria-pressed")==="false" && [...document.querySelectorAll("details.tool")].every(e=>!e.offsetParent)`, `shot:show-hide-02-tools-hidden`.
- **Show tools again.** `click:#btn-tools`, then `expect:document.getElementById("btn-tools").getAttribute("aria-pressed")==="true" && [...document.querySelectorAll("details.tool")].filter(e=>e.offsetParent).length===5`.
- **Thinking.** After `click:#btn-expand`: `expect:!!document.querySelector(".thinking").offsetParent`, `click:#btn-thinking`, `expect:!document.querySelector(".thinking").offsetParent`.
- **System rows.** `expect:[...document.querySelectorAll(".sys")].every(e=>e.offsetParent)` (visible without expanding), `click:#btn-system`, `expect:[...document.querySelectorAll(".sys")].every(e=>!e.offsetParent)`, `shot:show-hide-03-system-hidden`.

One command for the whole journey:

```bash
python3 -B $V drive $RUN $RUN/out/en.html 'click:#btn-expand' \
  'expect:[...document.querySelectorAll("details.tool")].filter(e=>e.offsetParent).length===5' 'shot:show-hide-01-before' \
  'click:#btn-tools' \
  'expect:document.getElementById("btn-tools").getAttribute("aria-pressed")==="false" && [...document.querySelectorAll("details.tool")].every(e=>!e.offsetParent)' \
  'shot:show-hide-02-tools-hidden' \
  'click:#btn-tools' 'expect:[...document.querySelectorAll("details.tool")].filter(e=>e.offsetParent).length===5' \
  'click:#btn-thinking' 'expect:!document.querySelector(".thinking").offsetParent' \
  'click:#btn-system' 'expect:[...document.querySelectorAll(".sys")].every(e=>!e.offsetParent)' 'shot:show-hide-03-system-hidden'
```

## Gotchas

- Before expanding, all 5 tool calls and the thinking block are already invisible (inside the collapsed message). An "everything hidden after the click" check passes trivially unless you expand first.
- The toggles are not saved: a reload shows everything again. Only the TOC state is saved.
- On the phone layout the buttons keep their ids; only the icon-only labels change.
