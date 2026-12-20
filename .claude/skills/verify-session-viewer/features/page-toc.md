# Table of contents

The page has a table of contents with one entry per message. On wide screens it is a sidebar that the user turns off and on, and the choice is remembered; on phones it is an overlay that closes after picking an entry. The entry for the message in view is highlighted.

## Sub-features

- `toc-entries` one `nav.toc a` per message, linking to its `id` (fixture: `#m0`, `#m1`, `#m2`, `#m8`).
- `toc-toggle-wide` `#btn-toc` hides/shows the sidebar, sets `aria-pressed` and saves `localStorage["ccsv:toc"]`.
- `toc-overlay-narrow` at 860 px or less the TOC starts hidden; `#btn-toc` opens it as an overlay; picking an entry closes it and jumps to the message.
- `toc-active` the entry of the message in view gets `.active`.

## How to get to it (user POV)

- Click the `☰ Contents` button at the left of the toolbar (`☰ 目次` in Japanese), then an entry.

## Driving it with verify.py

Preconditions:

- `$RUN/out/en.html` (and for the phone check `$RUN/out/ja.html`) rendered from the fixture.

- **Entries.** `expect:[...document.querySelectorAll(".toc a")].map(a=>a.getAttribute("href")).join()==="#m0,#m1,#m2,#m8"`.
- **Wide toggle.** At `--viewport 1280x900`: `expect:!!document.querySelector(".toc").offsetParent && document.getElementById("btn-toc").getAttribute("aria-pressed")==="true"`, `shot:toc-01-wide-on`, `click:#btn-toc`, then `expect:!document.querySelector(".toc").offsetParent && localStorage.getItem("ccsv:toc")==="off" && document.getElementById("btn-toc").getAttribute("aria-pressed")==="false"`, `shot:toc-02-wide-off`.
- **Phone overlay.** `drive $RUN $RUN/out/ja.html --viewport 500x1000 --dark` with `expect:!document.querySelector(".toc").offsetParent`, `click:#btn-toc`, `expect:document.body.classList.contains("toc-open") && document.querySelector(".toc").getBoundingClientRect().width>0`, `shot:toc-03-phone-open`, `click:.toc a[href="#m2"]`, `expect:!document.body.classList.contains("toc-open") && location.hash==="#m2"`.
- **Active entry.** At `--viewport 1280x500`, for each of `#m0`, `#m1`, `#m2`, `#m8`: `click:.toc a[href="#m1"]`, `wait:1000`, `expect:document.querySelector('.toc a[href="#m1"]').classList.contains("active")` (one `drive` per entry, so the start state is the same).

## Gotchas

- Each `drive` starts with an empty profile, so the saved `ccsv:toc` does not carry to the next `drive`. To prove persistence, reload inside one drive: `eval:location.reload()`, `wait:500`, then check `document.body.classList.contains("toc-off")`.
- `aria-pressed` means "visible", and on phones it starts `"false"` because the overlay is closed.
- The fixture page is short. At 900 px height the page cannot scroll far enough, so every TOC jump ends near the bottom and `#m2` is highlighted whatever you picked. That is the fixture, not a bug: use `--viewport 1280x500` for the active-entry check.
- TOC jumps scroll smoothly. Wait about 1000 ms before reading `.active` or `scrollY`.
