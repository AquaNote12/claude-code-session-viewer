# Download and copy the page

A user saves the page with `Download` or puts its HTML on the clipboard with `Copy`. Both use a snapshot of the page as it loaded, so toggles and folds the user changed are not baked in. A toast confirms the action.

## Sub-features

- `download-file` saves a file named from the data block (`<title>_<id8>_<lang>.html`) whose content is the as-loaded page.
- `download-snapshot` the downloaded file does not contain UI state changed before the click.
- `copy-toast` `Copy` shows `Copied the HTML to the clipboard` (or a failure toast).

## How to get to it (user POV)

- Click `⬇ Download` or `📋 Copy` at the right of the toolbar (`ダウンロード` / `コピー` in Japanese).

## Driving it with verify.py

Preconditions:

- `$RUN/out/en.html` rendered from the fixture. `$RUN/evidence/downloads/` is empty.

- **Download after a UI change.** `click:#btn-tools` (state changed), `click:#btn-download`, `wait:1000`, `expect:document.getElementById("toast").textContent==="Downloaded"`, `shot:download-01-toast`.
- **File on disk.** `ls $RUN/evidence/downloads/` shows `Sample_session_00000000_en.html`. Then `grep -o 'hide-tools' <file> | wc -l` gives the same count (2: the stylesheet and app.js) for the download and for `$RUN/out/en.html`, and `grep -c '<body class=' <download>` is 0: the body class set by the click was not saved. And `python3 -B $V cli $RUN -- --lang en open $RUN/evidence/downloads/Sample_session_00000000_en.html` exits 0: the download is still a page this version generated.
- **Copy.** `click:#btn-copy`, `wait:300`, `expect:document.getElementById("toast").textContent==="Copied the HTML to the clipboard"`.

## Gotchas

- The clipboard content cannot be read back: on `file://` the page uses the `execCommand` fallback, and headless Chrome keeps its own clipboard (the user's clipboard is not touched). The toast is the only observable result; say so when reporting.
- The download file name comes from `script#ccsv-data` (`filename`), not from `--out`.
- `cleanup` keeps `evidence/downloads/`. Remove it by hand only if the user asks.
