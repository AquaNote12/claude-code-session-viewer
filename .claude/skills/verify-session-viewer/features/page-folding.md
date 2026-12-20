# Fold long messages

Long messages start collapsed with a summary (for Claude: the start of its last text and the tools it used). A user expands one with its fold button or by clicking the summary, and expands or collapses all at once from the toolbar.

## Sub-features

- `fold-initial` long messages start collapsed with a `.msg-summary`.
- `fold-button` the `.fold-btn` toggles one message and its `aria-expanded` / label (`Show all` ↔ `Collapse`).
- `fold-summary-click` clicking the summary expands the message.
- `fold-all` `#btn-expand` and `#btn-collapse` act on every `.msg.long`.

## How to get to it (user POV)

- Click the fold button (`Show all` / `Collapse`, `全文を表示` / `折り畳む`) at the bottom of a long bubble, or click its summary.
- Click `Expand all` / `Collapse long messages` in the toolbar (`すべて展開` / `長文を折り畳む` in Japanese).

## Driving it with verify.py

Preconditions:

- `$RUN/out/en.html` rendered from the fixture. The fixture has one long message, `#m1` (Claude).

- **Initial state.** `expect:document.querySelector("#m1").classList.contains("collapsed") && document.querySelector("#m1 .fold-btn").getAttribute("aria-expanded")==="false"`, `shot:fold-01-collapsed`.
- **Expand by button.** `click:#m1 .fold-btn`, then `expect:!document.querySelector("#m1").classList.contains("collapsed") && document.querySelector("#m1 .fold-btn").getAttribute("aria-expanded")==="true"`, `shot:fold-02-expanded`.
- **Collapse by button.** `click:#m1 .fold-btn`, `expect:document.querySelector("#m1").classList.contains("collapsed")`.
- **Expand by summary.** `click:#m1 .msg-summary`, `expect:!document.querySelector("#m1").classList.contains("collapsed")`.
- **All.** `click:#btn-collapse`, `expect:document.querySelectorAll(".msg.long.collapsed").length===document.querySelectorAll(".msg.long").length`; `click:#btn-expand`, `expect:document.querySelectorAll(".msg.collapsed").length===0`.

## Gotchas

- The fold button text is localized; assert `aria-expanded`, not the label.
- The fixture has a single long message, so "all" is only weakly exercised. To test several, render your own JSONL with more long messages.
- The page sets `scroll-behavior: smooth`. `click:` scrolls instantly before measuring, but the page's own scrolling (collapsing scrolls the message into view, TOC links jump) is smooth: add `wait:500` before a `shot` or a position check.
