#!/usr/bin/env python3
"""Drive claude-code-session-viewer the way a user does, and keep the evidence.

Standard library only (Python 3.9+). The page is driven in headless Chrome over the DevTools protocol.

    verify.py doctor                      read-only: is this machine and checkout fit to drive?
    verify.py new-run                     create a run directory, print its path
    verify.py cli RUN -- <args>           run render_session.py with HOME isolated inside RUN
    verify.py drive RUN PAGE STEP...      open PAGE in headless Chrome and run the steps in order
    verify.py cleanup RUN                 kill the Chrome this tool started for RUN, remove scratch state

See ../SKILL.md for the step syntax and the evidence layout.
"""

import base64
import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SCRIPT = REPO / "skills" / "claude-code-session-viewer" / "scripts" / "render_session.py"
FIXTURE = REPO / "tests" / "fixtures" / "00000000-0000-4000-8000-000000000001.jsonl"
RUNS_ROOT = Path(os.environ.get("CCSV_VERIFY_ROOT", Path(tempfile.gettempdir()) / "ccsv-verify"))
CHROME_CANDIDATES = [
    os.environ.get("CHROME", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    shutil.which("google-chrome") or "",
    shutil.which("chromium") or "",
    shutil.which("chromium-browser") or "",
]


def chrome_path():
    for c in CHROME_CANDIDATES:
        if c and Path(c).exists():
            return c
    return None


# ---------------------------------------------------------------- minimal WebSocket client (RFC 6455)

class WS:
    def __init__(self, url):
        assert url.startswith("ws://"), url
        hostport, path = url[5:].split("/", 1)
        host, port = hostport.split(":")
        self.sock = socket.create_connection((host, int(port)), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(("GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (path, hostport, key)).encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(1)
            if not chunk:
                raise RuntimeError("websocket handshake failed")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError("websocket handshake refused: %r" % head[:200])
        self.next_id = 0
        self.events = []

    def _recv_exact(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise RuntimeError("websocket closed")
            buf += chunk
        return buf

    def send_text(self, text):
        data = text.encode()
        head = bytearray([0x81])
        n = len(data)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127)
            head += struct.pack(">Q", n)
        mask = os.urandom(4)
        head += mask
        self.sock.sendall(bytes(head) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv_text(self):
        parts = []
        while True:
            b0, b1 = self._recv_exact(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            payload = self._recv_exact(n)
            opcode = b0 & 0x0F
            if opcode == 0x8:
                raise RuntimeError("websocket closed by peer")
            if opcode in (0x9, 0xA):
                continue
            parts.append(payload)
            if b0 & 0x80:
                return b"".join(parts).decode()

    def call(self, method, **params):
        self.next_id += 1
        my_id = self.next_id
        self.send_text(json.dumps({"id": my_id, "method": method, "params": params}))
        while True:
            msg = json.loads(self.recv_text())
            if msg.get("id") == my_id:
                if "error" in msg:
                    raise RuntimeError("%s: %s" % (method, msg["error"]))
                return msg.get("result", {})
            self.events.append(msg)


# ---------------------------------------------------------------- run directories

def run_dir(arg):
    run = Path(arg).resolve()
    if not (run / "run.json").exists():
        sys.exit("not a run directory (no run.json): %s" % run)
    return run


def log(run, record):
    with open(run / "evidence" / "log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def cmd_new_run(_args):
    RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=RUNS_ROOT))
    for d in ("evidence", "evidence/downloads", "out", "home", "scratch"):
        (run / d).mkdir(parents=True, exist_ok=True)
    # An isolated HOME holding a copy of the fixture, so `list` and `render <id>` never read the user's sessions.
    proj = run / "home" / ".claude" / "projects" / "-verify-fixture-project"
    proj.mkdir(parents=True)
    shutil.copy2(FIXTURE, proj / FIXTURE.name)
    sub_src = FIXTURE.with_suffix("")
    if sub_src.is_dir():
        shutil.copytree(sub_src, proj / sub_src.name)
    git = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    (run / "run.json").write_text(json.dumps({"repo": str(REPO), "commit": git, "created": time.time(),
                                              "chrome_pids": []}, indent=2))
    print(run)


def cmd_cli(args):
    run = run_dir(args[0])
    rest = args[1:]
    if rest and rest[0] == "--":
        rest = rest[1:]
    # `open` would start the user's real browser. webbrowser honours BROWSER, so record the URL instead.
    env = dict(os.environ, HOME=str(run / "home"), BROWSER="echo VERIFY-BROWSER-OPEN %s")
    p = subprocess.run([sys.executable, "-B", str(SCRIPT)] + rest, cwd=str(run / "scratch"), env=env,
                       capture_output=True, text=True)
    sys.stdout.write(p.stdout)
    sys.stderr.write(p.stderr)
    log(run, {"cli": rest, "exit": p.returncode, "stdout": p.stdout, "stderr": p.stderr})
    sys.exit(p.returncode)


# ---------------------------------------------------------------- driving the page

def start_chrome(run, width, height):
    chrome = chrome_path()
    if not chrome:
        sys.exit("Chrome not found (set CHROME)")
    profile = Path(tempfile.mkdtemp(prefix="profile-", dir=run / "scratch"))
    proc = subprocess.Popen([chrome, "--headless=new", "--disable-gpu", "--no-first-run",
                             "--no-default-browser-check", "--hide-scrollbars", "--remote-debugging-port=0",
                             "--remote-allow-origins=*", "--user-data-dir=" + str(profile),
                             "--window-size=%d,%d" % (width, height), "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    meta = json.loads((run / "run.json").read_text())
    meta["chrome_pids"].append(proc.pid)
    (run / "run.json").write_text(json.dumps(meta, indent=2))
    port_file = profile / "DevToolsActivePort"
    for _ in range(200):
        if port_file.exists() and port_file.read_text().strip():
            break
        if proc.poll() is not None:
            sys.exit("Chrome exited early (code %s)" % proc.returncode)
        time.sleep(0.05)
    else:
        proc.kill()
        sys.exit("Chrome did not open a DevTools port")
    port = int(port_file.read_text().split()[0])
    return proc, port


def page_ws(port):
    for _ in range(100):
        targets = json.load(urllib.request.urlopen("http://127.0.0.1:%d/json/list" % port, timeout=5))
        pages = [t for t in targets if t.get("type") == "page"]
        if pages:
            return pages[0]["webSocketDebuggerUrl"]
        time.sleep(0.05)
    raise RuntimeError("no page target")


def evaluate(ws, expr):
    r = ws.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
    if "exceptionDetails" in r:
        raise RuntimeError("JS error: %s" % json.dumps(r["exceptionDetails"])[:500])
    return r.get("result", {}).get("value")


def wait_load(ws):
    for _ in range(200):
        if evaluate(ws, "document.readyState") == "complete":
            return
        time.sleep(0.05)
    raise RuntimeError("page did not finish loading")


def click(ws, selector):
    # A real mouse click at the element's centre, so the page's own listeners run as they do for a user.
    # behavior:'instant' because the page sets scroll-behavior: smooth, and a smooth scroll would still be
    # moving when the rectangle is measured, so the click would land beside the element.
    box = evaluate(ws, """(function(){var e=document.querySelector(%s); if(!e) return null;
        e.scrollIntoView({block:'center', behavior:'instant'}); var r=e.getBoundingClientRect();
        return {x:r.left+r.width/2, y:r.top+r.height/2, w:r.width, h:r.height};})()""" % json.dumps(selector))
    if not box:
        raise RuntimeError("no element matches %s" % selector)
    if box["w"] == 0 or box["h"] == 0:
        raise RuntimeError("element is not visible: %s" % selector)
    for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
        ws.call("Input.dispatchMouseEvent", type=kind, x=box["x"], y=box["y"], button="left", clickCount=1)
    return box


def run_steps(run, ws, steps):
    results = []
    for step in steps:
        kind, _, arg = step.partition(":")
        rec = {"step": step}
        if kind == "eval":
            rec["value"] = evaluate(ws, arg)
        elif kind == "click":
            rec["box"] = click(ws, arg)
        elif kind == "wait":
            time.sleep(int(arg) / 1000.0)
        elif kind == "shot":
            name = arg if arg.endswith(".png") else arg + ".png"
            data = ws.call("Page.captureScreenshot", format="png", captureBeyondViewport=False)["data"]
            path = run / "evidence" / name
            path.write_bytes(base64.b64decode(data))
            rec["file"] = str(path)
        elif kind == "expect":
            # expect:<js expression that must be truthy>
            value = evaluate(ws, arg)
            rec["value"] = value
            if not value:
                rec["ok"] = False
                results.append(rec)
                print(json.dumps(rec, ensure_ascii=False))
                raise AssertionError("expectation failed: %s" % arg)
            rec["ok"] = True
        else:
            raise SystemExit("unknown step kind %r (use eval:, click:, wait:, shot:, expect:)" % kind)
        results.append(rec)
        print(json.dumps(rec, ensure_ascii=False))
    return results


def cmd_drive(args):
    import argparse
    ap = argparse.ArgumentParser(prog="verify.py drive")
    ap.add_argument("run")
    ap.add_argument("page", help="path to a generated .html page")
    ap.add_argument("--viewport", default="1280x900", help="WIDTHxHEIGHT; <= 860 wide gets the phone layout")
    ap.add_argument("--dark", action="store_true", help="emulate prefers-color-scheme: dark")
    ap.add_argument("steps", nargs="*")
    a = ap.parse_args(args)
    run = run_dir(a.run)
    page = Path(a.page).resolve(strict=True)
    width, height = (int(v) for v in a.viewport.lower().split("x"))
    proc, port = start_chrome(run, width, height)
    ok = False
    try:
        ws = WS(page_ws(port))
        ws.call("Page.enable")
        ws.call("Runtime.enable")
        ws.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1,
                mobile=width <= 860)
        if a.dark:
            ws.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark"}])
        ws.call("Browser.setDownloadBehavior", behavior="allow",
                downloadPath=str(run / "evidence" / "downloads"), eventsEnabled=True)
        ws.call("Page.navigate", url=page.as_uri())
        wait_load(ws)
        errors = [e for e in ws.events if e.get("method") == "Runtime.exceptionThrown"]
        results = run_steps(run, ws, a.steps)
        errors += [e for e in ws.events if e.get("method") == "Runtime.exceptionThrown"]
        if errors:
            print(json.dumps({"page_errors": errors}, ensure_ascii=False)[:2000])
        ok = not errors
        log(run, {"drive": str(page), "viewport": a.viewport, "dark": a.dark, "results": results,
                  "page_errors": len(errors)})
    except AssertionError as e:
        log(run, {"drive": str(page), "viewport": a.viewport, "failed": str(e)})
        print(str(e), file=sys.stderr)
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()
    sys.exit(0 if ok else 1)


# ---------------------------------------------------------------- doctor and cleanup

def cmd_doctor(_args):
    problems = []
    print("python:", sys.version.split()[0])
    if sys.version_info < (3, 9):
        problems.append("Python 3.9+ is required")
    print("repo:", REPO)
    print("render script:", SCRIPT, "OK" if SCRIPT.exists() else "MISSING")
    if not SCRIPT.exists():
        problems.append("render_session.py not found")
    else:
        p = subprocess.run([sys.executable, "-B", str(SCRIPT), "--lang", "en", "--help"], capture_output=True, text=True)
        print("render --help exit:", p.returncode)
        if p.returncode != 0:
            problems.append("render_session.py --help failed: " + p.stderr[-300:])
    print("fixture:", FIXTURE, "OK" if FIXTURE.exists() else "MISSING")
    if not FIXTURE.exists():
        problems.append("fixture missing")
    chrome = chrome_path()
    print("chrome:", chrome or "NOT FOUND")
    if not chrome:
        problems.append("no Chrome/Chromium (set CHROME)")
    head = subprocess.run(["git", "-C", str(REPO), "log", "-1", "--format=%h %s"], capture_output=True, text=True)
    print("HEAD:", head.stdout.strip())
    print("runs root:", RUNS_ROOT)
    if problems:
        print("NOT READY:\n  " + "\n  ".join(problems))
        sys.exit(1)
    print("READY")


def cmd_cleanup(args):
    run = run_dir(args[0])
    meta = json.loads((run / "run.json").read_text())
    for pid in meta.get("chrome_pids", []):
        try:
            os.killpg(pid, signal.SIGTERM)  # start_new_session=True made the pid its own group leader
            print("stopped chrome group", pid)
        except ProcessLookupError:
            pass
        except PermissionError:
            print("not ours to kill:", pid)
    meta["chrome_pids"] = []
    (run / "run.json").write_text(json.dumps(meta, indent=2))
    for d in ("scratch", "home"):
        shutil.rmtree(run / d, ignore_errors=True)
    print("kept evidence:", run / "evidence")
    print("kept pages:", run / "out")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, rest = sys.argv[1], sys.argv[2:]
    handlers = {"doctor": cmd_doctor, "new-run": cmd_new_run, "cli": cmd_cli, "drive": cmd_drive,
                "cleanup": cmd_cleanup}
    if cmd not in handlers:
        sys.exit(__doc__)
    if cmd in ("cli", "cleanup") and not rest:
        sys.exit(__doc__)
    handlers[cmd](rest)


if __name__ == "__main__":
    main()
