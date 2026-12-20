"""Finding session files and parsing transcripts.

This is the only module that knows Claude Code's JSONL transcript format. The format is internal
and undocumented, so when a Claude Code update changes it, the fix belongs here.
"""

import json
import os
import re
import textwrap
from pathlib import Path

from .i18n import t
from .markdown import md_to_html
from .util import ANSI_RE, esc, fmt_num, load_jsonl, one_line, parse_ts, pre

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude"))
PROJECTS_DIR = CLAUDE_DIR / "projects"
SUBAGENT_MAX_DEPTH = 2


class SessionLookupError(Exception):
    """The session ID did not match exactly one session file. The message is user-facing."""


# ---------------------------------------------------------------------------
# Finding session files
# ---------------------------------------------------------------------------

def all_session_files():
    if not PROJECTS_DIR.is_dir():
        return []
    return [p for p in PROJECTS_DIR.glob("*/*.jsonl") if p.is_file()]


def project_dir_name(path):
    """Claude Code stores each project's sessions in a directory named after the project path."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


SESSION_ID_RE = re.compile(r"[0-9A-Za-z][0-9A-Za-z-]{3,}")


def resolve_session(arg):
    p = Path(arg).expanduser()
    if p.suffix == ".jsonl" and p.is_file():
        return p
    # At least 4 characters, so that an empty or tiny argument (e.g. an unsubstituted variable)
    # cannot quietly pick some other session.
    if not SESSION_ID_RE.fullmatch(arg or ""):
        raise SessionLookupError(t("err_session_id", arg=arg))
    hits = [f for f in all_session_files() if f.stem.startswith(arg)]
    if not hits:
        raise SessionLookupError(t("err_not_found", arg=arg, dir=PROJECTS_DIR))
    exact = [f for f in hits if f.stem == arg]
    if exact:
        hits = exact
    if len(hits) > 1:
        lines = "\n".join("  %s" % f for f in hits[:10])
        raise SessionLookupError(t("err_ambiguous") + "\n" + lines)
    return hits[0]


def peek_session(path):
    """Read just the title, the first user prompt and the working directory, for the session list."""
    title = custom = first = None
    cwd = None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if first and cwd and '"custom-title"' not in line and '"ai-title"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if not isinstance(d, dict):
                    continue
                kind = d.get("type")
                if kind == "custom-title" and isinstance(d.get("customTitle"), str):
                    custom = d["customTitle"]
                elif kind == "ai-title" and isinstance(d.get("aiTitle"), str):
                    title = d["aiTitle"]
                if cwd is None and isinstance(d.get("cwd"), str) and d["cwd"]:
                    cwd = d["cwd"]
                if first is None and kind == "user" and not d.get("isMeta") and not d.get("isCompactSummary"):
                    texts = user_texts(d)
                    text = clean_prompt_text(" ".join(texts))[0]
                    if text.strip():
                        first = text
    except (OSError, ValueError, TypeError):
        pass  # one unreadable file must not stop the whole list
    return custom or title, first, cwd


# ---------------------------------------------------------------------------
# Record helpers
# ---------------------------------------------------------------------------

def user_texts(rec):
    msg = rec.get("message") or {}
    c = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(c, str):
        return [c]
    if isinstance(c, list):
        return [b["text"] for b in c if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)]
    return []


PROMPT_TAG_OPEN_RE = re.compile(r"<(ide_opened_file|ide_selection|system-reminder)>")
IDE_TAG_SCAN_CHARS = 2000


def clean_prompt_text(text):
    """Remove tags injected by the IDE and others; return (text, notes).

    Scans with str.find instead of a lazy regex: with many opening tags and no closing tag, a regex
    would rescan to the end of the text for every opening tag (quadratic time).
    """
    text = text or ""
    notes, kept, pos, unclosed = [], [], 0, set()
    while True:
        m = PROMPT_TAG_OPEN_RE.search(text, pos)
        while m and m.group(1) in unclosed:
            m = PROMPT_TAG_OPEN_RE.search(text, m.end())
        if not m:
            break
        tag = m.group(1)
        close = text.find("</%s>" % tag, m.end())
        if close < 0:
            unclosed.add(tag)  # no closing tag later in the text, so no later opening tag can match either
            continue
        kept.append(text[pos:m.start()])
        body = text[m.end():close].strip()
        pos = close + len(tag) + 3
        if tag == "ide_opened_file":
            # The patterns below only look at the start of the body: on a huge body full of repeated
            # phrases, a lazy (.+?) would take quadratic time.
            fm = re.search(r"opened the file (.+?) in the IDE", body[:IDE_TAG_SCAN_CHARS])
            notes.append((t("ide_opened_file"), fm.group(1) if fm else body, False))
        elif tag == "ide_selection":
            fm = re.search(r"selected the lines (\d+) to (\d+) from (.+?):", body[:IDE_TAG_SCAN_CHARS])
            if fm:
                label = t("ide_selection_range", file=fm.group(3), start=fm.group(1), end=fm.group(2))
            else:
                label = t("ide_selection")
            notes.append((label, body, True))
    kept.append(text[pos:])
    return "".join(kept).strip(), notes


def tag_value(text, tag):
    """The content of the first <tag>...</tag> in text (linear time; see clean_prompt_text)."""
    text = text or ""
    start = text.find("<%s>" % tag)
    if start < 0:
        return ""
    start += len(tag) + 2
    end = text.find("</%s>" % tag, start)
    return text[start:end].strip() if end >= 0 else ""


def command_output(text):
    return tag_value(text, "local-command-stdout") or tag_value(text, "local-command-stderr")


def origin_kind(fields, text):
    """Claude Code omits the origin on some records (older transcripts, and a subagent's opening prompt); those
    count as the human's, except task notifications. Text the desktop app sends for the user (its "Create PR"
    button) has a human origin and textNotTyped."""
    origin = fields.get("origin")
    kind = origin.get("kind") if isinstance(origin, dict) else None
    if not isinstance(kind, str) or not kind:
        queued = fields.get("commandMode") == "task-notification"
        kind = "task-notification" if queued or text.lstrip().startswith("<task-notification>") else "human"
    return "not-typed" if kind == "human" and fields.get("textNotTyped") else kind


COORDINATOR_PREAMBLE = "The coordinator sent a message while you were working:\n"


def peer_message(origin, text):
    report = origin.get("handbackReportText")
    if isinstance(report, str) and report.strip():
        return report
    start = text.find("<agent-message")
    if start >= 0:
        text = text[text.find(">", start) + 1:].partition("</agent-message>")[0]
    _, found, report = text.partition("The report follows:")
    return textwrap.dedent(report if found else text).strip()


SAFE_IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")
BASE64_RE = re.compile(r"[A-Za-z0-9+/=\s]+")
HTTP_URL_RE = re.compile(r"https?://", re.I)


def image_src(block):
    """A data: URL for an embedded image, or None.

    Only base64 images of common raster types are embedded. Images given by URL are not loaded:
    the page must not contact other servers when it is opened (that would tell them it was viewed).
    """
    src = block.get("source")
    if not isinstance(src, dict) or src.get("type") != "base64":
        return None
    data, media_type = src.get("data"), src.get("media_type", "image/png")
    if media_type not in SAFE_IMAGE_TYPES or not isinstance(data, str) or not BASE64_RE.fullmatch(data):
        return None
    return "data:%s;base64,%s" % (media_type, re.sub(r"\s+", "", data))


def link_html(url):
    """A link for http(s) URLs; anything else (e.g. javascript:) is shown as plain text."""
    if HTTP_URL_RE.match(url):
        return '<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (esc(url), esc(url))
    return esc(url)


# ---------------------------------------------------------------------------
# Token usage
# ---------------------------------------------------------------------------

USAGE_KEYS = ("input", "cache_create", "cache_read", "output")


def new_usage():
    return dict.fromkeys(USAGE_KEYS, 0)


def add_usage(dst, src):
    for k in USAGE_KEYS:
        dst[k] += src.get(k, 0)
    return dst


def usage_from_api(u):
    """Reduce an API usage object to the four numbers we display."""
    def n(key):
        v = u.get(key)
        return v if isinstance(v, int) else 0
    return {"input": n("input_tokens"), "cache_create": n("cache_creation_input_tokens"),
            "cache_read": n("cache_read_input_tokens"), "output": n("output_tokens")}


def usage_input(u):
    return u["input"] + u["cache_create"] + u["cache_read"]


def has_usage(u):
    return bool(u) and any(u[k] for k in USAGE_KEYS)


# ---------------------------------------------------------------------------
# Transcript -> display items
# ---------------------------------------------------------------------------

class Builder:
    """Read records in order and turn them into a list of items: user bubbles, Claude bubbles and system rows.

    Item shapes (dicts):
      user       kind, ts, text, notes, attachments, tag
      assistant  kind, ts, parts, models, efforts, usage, sub_usage
      system     kind, ts, label, body, body_is_html, level, fold
    A Claude bubble's parts are text, thinking, tool and event dicts.
    """

    def __init__(self, session_path, include_subagents=True, depth=0):
        self.path = Path(session_path)
        self.records = load_jsonl(self.path)
        self.items = []
        self.tools = {}           # tool_use_id -> part
        self.current = None       # Claude bubble being assembled
        self.in_mode = {}
        self.seen_tasks = set()
        self.depth = depth
        self.subagents = self._index_subagents() if include_subagents and depth < SUBAGENT_MAX_DEPTH else {}
        self.meta = {"title": None, "custom_title": None, "cwd": None, "branch": None, "version": None,
                     "session_id": self.path.stem, "start": None, "end": None, "models": [], "prs": []}
        self.seen_usage_ids = set()
        self.usage = new_usage()          # this thread only
        self.sub_usage = new_usage()      # subagents below this thread (including nested ones)
        self.usage_by_model = {}          # per model, including subagents

    def total_usage(self):
        return add_usage(add_usage(new_usage(), self.usage), self.sub_usage)

    def _count_usage(self, msg, model, bubble):
        """One response is split across several records that carry the same usage, so each message.id is
        counted once."""
        msg_id = msg.get("id")
        if not isinstance(msg.get("usage"), dict) or msg_id in self.seen_usage_ids:
            return
        if msg_id:
            self.seen_usage_ids.add(msg_id)
        usage = usage_from_api(msg["usage"])
        add_usage(self.usage, usage)
        add_usage(bubble["usage"], usage)
        add_usage(self.usage_by_model.setdefault(model or t("unknown_model"), new_usage()), usage)

    def _tool_part(self, result_block):
        tool_use_id = result_block.get("tool_use_id")
        return self.tools.get(tool_use_id) if isinstance(tool_use_id, str) else None

    # --- subagents ------------------------------------------------------------
    def _index_subagents(self):
        result = {}
        sub_dir = self.path.with_suffix("") / "subagents"
        if not sub_dir.is_dir():
            return result
        for meta_path in sub_dir.glob("*.meta.json"):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            jsonl = meta_path.with_name(meta_path.name.replace(".meta.json", ".jsonl"))
            if meta.get("toolUseId") and jsonl.is_file():
                result[meta["toolUseId"]] = (jsonl, meta)
        return result

    def _attach_subagent(self, part, bubble):
        jsonl, _ = part["subagent"]
        sub = Builder(jsonl, depth=self.depth + 1)
        part["sub_items"] = sub.build()
        total = sub.total_usage()
        part["sub_usage"] = total
        add_usage(self.sub_usage, total)
        add_usage(bubble["sub_usage"], total)
        for model, u in sub.usage_by_model.items():
            add_usage(self.usage_by_model.setdefault(model, new_usage()), u)

    # --- bubbles --------------------------------------------------------------
    def close_assistant(self):
        if self.current and self.current["parts"]:
            self.items.append(self.current)
        self.current = None

    def assistant(self, ts):
        if self.current is None:
            self.current = {"kind": "assistant", "ts": ts, "parts": [], "models": [], "efforts": [],
                            "usage": new_usage(), "sub_usage": new_usage()}
        return self.current

    def add_system(self, ts, label, body=None, body_is_html=False, level="info", fold=False):
        self.close_assistant()
        self.items.append({"kind": "system", "ts": ts, "label": label, "body": body,
                           "body_is_html": body_is_html, "level": level, "fold": fold})

    def add_event(self, ts, label, body=None, fold=True):
        """A small event shown inside a Claude bubble (e.g. a skill being loaded)."""
        self.assistant(ts)["parts"].append({"type": "event", "label": label, "body": body, "fold": fold})

    def _add_command_output(self, ts, out):
        self.add_system(ts, t("command_output"), pre(out), body_is_html=True, level="command", fold=len(out) > 400)

    def add_user(self, ts, text, notes, attachments, tag=None):
        self.close_assistant()
        self.items.append({"kind": "user", "ts": ts, "text": text, "notes": notes,
                           "attachments": attachments, "tag": tag})

    # --- main loop ------------------------------------------------------------
    def build(self):
        for rec in self.records:
            ts = None
            try:
                self._collect_meta(rec)
                kind = rec.get("type")
                ts = parse_ts(rec.get("timestamp"))
                if kind == "user":
                    self._on_user(rec, ts)
                elif kind == "assistant":
                    self._on_assistant(rec, ts)
                elif kind == "attachment":
                    self._on_attachment(rec, ts)
                elif kind == "system":
                    self._on_system(rec, ts)
                elif kind == "pr-link":
                    url = rec.get("prUrl")
                    if isinstance(url, str) and url and url not in self.meta["prs"]:
                        self.meta["prs"].append(url)
                        self.add_system(ts, t("pr_linked"), link_html(url), body_is_html=True)
            except Exception as e:  # one unreadable record must not stop the whole page
                self.add_system(ts, t("record_error", error=type(e).__name__), level="warn")
        self.close_assistant()
        return self.items

    def _collect_meta(self, rec):
        m = self.meta
        kind = rec.get("type")
        # Only strings are taken: anything else in these fields would break file names and output.
        if kind == "ai-title" and isinstance(rec.get("aiTitle"), str) and rec["aiTitle"]:
            m["title"] = rec["aiTitle"]
        elif kind == "custom-title" and isinstance(rec.get("customTitle"), str) and rec["customTitle"]:
            m["custom_title"] = rec["customTitle"]
        for key, field in (("cwd", "cwd"), ("branch", "gitBranch"), ("version", "version")):
            if isinstance(rec.get(field), str) and rec[field]:
                m[key] = rec[field]
        if kind in ("user", "assistant"):
            ts = parse_ts(rec.get("timestamp"))
            if ts:
                m["start"] = m["start"] or ts
                m["end"] = ts

    # --- user records ---------------------------------------------------------
    def _on_user(self, rec, ts):
        msg = rec.get("message") or {}
        content = msg.get("content")
        if rec.get("isCompactSummary"):
            text = content if isinstance(content, str) else "\n".join(user_texts(rec))
            self.add_system(ts, t("compact_summary"), md_to_html(text), body_is_html=True, fold=True)
            return
        blocks = content if isinstance(content, list) else [{"type": "text", "text": content or ""}]

        # Tool results
        results = [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_result"]
        for b in results:
            part = self._tool_part(b)
            if part is not None:
                part["result"] = b.get("content")
                part["is_error"] = bool(b.get("is_error"))
        if results:
            return

        texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
        joined = "\n".join(texts).strip()

        if self._add_by_sender(rec, joined, ts):
            return
        if rec.get("isMeta"):
            if joined.startswith("Base directory for this skill"):
                first = joined.split("\n", 1)[0]
                name = first.rsplit("/", 1)[-1]
                self.add_event(ts, t("skill_loaded", name=name), md_to_html(joined))
            return  # other meta records (image path notes, local command caveats, ...) are not shown

        media = [b for b in blocks if isinstance(b, dict) and b.get("type") in ("image", "document")]
        if not joined and not media:
            return
        if joined.startswith("<command-name>") or joined.startswith("<command-message>"):
            command = ("%s %s" % (tag_value(joined, "command-name"), tag_value(joined, "command-args"))).strip()
            self.add_system(ts, t("command_run", command=command), level="command")
            return
        if joined.startswith("<local-command-stdout>") or joined.startswith("<local-command-stderr>"):
            out = command_output(joined)
            if out:
                self._add_command_output(ts, out)
            return
        if re.fullmatch(r"\[Request interrupted by user[^\]]*\]", joined):
            self.add_system(ts, t("interrupted"), level="warn")
            return

        text, notes = clean_prompt_text(joined)
        attachments = [("image", image_src(b)) if b["type"] == "image"
                       else ("document", b.get("title") or t("document")) for b in media]
        if not text and not attachments:
            # A message that only carries IDE context is kept as a note.
            for label, body, _ in notes:
                self.add_system(ts, label, pre(body) if body else None, body_is_html=True, fold=True)
            return
        self.add_user(ts, text, notes, attachments)

    def _add_by_sender(self, fields, text, ts):
        kind = origin_kind(fields, text)
        if kind == "human":
            return False
        if kind == "peer":
            origin = fields["origin"]
            name = origin.get("name")
            if origin.get("handback"):
                label = t("subagent_report", type=name or "agent")
            else:
                label = t("peer_message_from", name=name) if name else t("peer_message")
            self.add_system(ts, label, md_to_html(peer_message(origin, text)), body_is_html=True,
                            level="task", fold=True)
        elif kind == "coordinator" and self.depth:
            text, notes = clean_prompt_text(text.removeprefix(COORDINATOR_PREAMBLE))
            self.add_user(ts, text, notes, [], tag=t("sent_while_working"))
        elif fields.get("isMeta"):
            pass
        elif kind == "task-notification":
            self._task_notification(text, ts)
        else:
            label = t("sent_by_app") if kind == "not-typed" else t("not_from_user", kind=kind)
            self.add_system(ts, label, md_to_html(text), body_is_html=True, level="note", fold=True)
        return True

    def _task_notification(self, text, ts):
        task_id = tag_value(text, "task-id")
        if task_id and task_id in self.seen_tasks:
            return
        self.seen_tasks.add(task_id)
        status = tag_value(text, "status")
        summary = tag_value(text, "summary")
        result = tag_value(text, "result")
        label = t("task_notification_status", status=status) if status else t("task_notification")
        if summary:
            label = t("task_notification_summary", label=label, summary=one_line(summary, 120))
        body = md_to_html(result) if result else None
        self.add_system(ts, label, body, body_is_html=True, level="task", fold=True)

    # --- assistant records ----------------------------------------------------
    def _on_assistant(self, rec, ts):
        msg = rec.get("message") or {}
        if rec.get("isApiErrorMessage"):
            text = "\n".join(b.get("text", "") for b in msg.get("content") or [] if isinstance(b, dict))
            self.add_system(ts, t("api_error"), pre(text), body_is_html=True, level="error")
            return
        bubble = self.assistant(ts)
        model = msg.get("model")
        if model and not model.startswith("<") and model not in bubble["models"]:
            bubble["models"].append(model)
            if model not in self.meta["models"]:
                self.meta["models"].append(model)
        effort = rec.get("effort") or rec.get("perTurnEffort")
        if effort and effort not in bubble["efforts"]:
            bubble["efforts"].append(effort)
        self._count_usage(msg, model, bubble)
        for b in msg.get("content") or []:
            if not isinstance(b, dict):
                continue
            bt = b.get("type")
            if bt == "text":
                if b.get("text", "").strip():
                    bubble["parts"].append({"type": "text", "text": b["text"]})
            elif bt == "thinking":
                if b.get("thinking", "").strip():
                    bubble["parts"].append({"type": "thinking", "text": b["thinking"]})
            elif bt in ("tool_use", "server_tool_use"):
                tool_id = b.get("id") if isinstance(b.get("id"), str) else None
                name = b.get("name") if isinstance(b.get("name"), str) else "?"
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                part = {"type": "tool", "id": tool_id, "name": name,
                        "input": inp, "result": None, "is_error": False, "subagent": None}
                sub = self.subagents.get(tool_id) if tool_id else None
                if sub:
                    part["subagent"] = sub
                    self._attach_subagent(part, bubble)
                if tool_id:
                    self.tools[tool_id] = part
                bubble["parts"].append(part)
            elif isinstance(bt, str) and bt.endswith("_tool_result"):
                part = self._tool_part(b)
                if part is not None:
                    part["result"] = b.get("content")

    # --- attachment records ---------------------------------------------------
    def _on_attachment(self, rec, ts):
        a = rec.get("attachment") or {}
        at = a.get("type")
        if at == "queued_command":
            prompt = a.get("prompt")
            if isinstance(prompt, list):
                text = "\n".join(b.get("text", "") for b in prompt if isinstance(b, dict))
            else:
                text = prompt or ""
            if self._add_by_sender(a, text, ts) or a.get("isMeta"):
                return
            text, notes = clean_prompt_text(text)
            if text:
                self.add_user(ts, text, notes, [], tag=t("sent_while_working"))
        elif at == "edited_text_file":
            self.add_system(ts, t("user_edited_file", file=a.get("filename", "")), level="note")
        elif at == "file":
            self.add_system(ts, t("file_attached", file=a.get("displayPath") or a.get("filename", "")), level="note")
        elif at in ("plan_mode", "auto_mode"):
            if self._switch_mode(at, True):
                self.add_system(ts, t(at + "_enter"), level="mode")
        elif at in ("plan_mode_exit", "auto_mode_exit"):
            if self._switch_mode(at[: -len("_exit")], False):
                body = t("plan_file", path=a["planFilePath"]) if a.get("planFilePath") else None
                self.add_system(ts, t(at), pre(body) if body else None, body_is_html=True, level="mode", fold=True)
        elif at in ("hook_success", "hook_error", "hook_blocking_error"):
            stderr = (a.get("stderr") or "").strip()
            exit_code = a.get("exitCode")
            if stderr or (exit_code not in (None, 0)) or at != "hook_success":
                body = "\n".join(x for x in (a.get("stdout", "").strip(), stderr) if x)
                self.add_event(ts, t("hook_event", name=a.get("hookName", ""), code=exit_code),
                               pre(body) if body else None)
        # Everything else (remaining-token notes, tool list deltas, environment info, ...) means little
        # to a human reader and is not shown.

    def _switch_mode(self, mode, entered):
        if self.in_mode.get(mode) == entered:
            return False
        self.in_mode[mode] = entered
        return True

    # --- system records -------------------------------------------------------
    def _on_system(self, rec, ts):
        st = rec.get("subtype")
        content = rec.get("content") or ""
        if st == "compact_boundary":
            cm = rec.get("compactMetadata") or {}
            raw_trigger = cm.get("trigger")
            trigger = {"manual": t("trigger_manual"), "auto": t("trigger_auto")}.get(raw_trigger, raw_trigger or "")
            if trigger and cm.get("preTokens"):
                label = t("compacted_trigger_tokens", trigger=trigger, tokens=fmt_num(cm["preTokens"]))
            elif trigger:
                label = t("compacted_trigger", trigger=trigger)
            else:
                label = t("compacted")
            self.add_system(ts, label, level="compact")
        elif st == "local_command":
            self._add_command_output(ts, command_output(content) or content)
        elif st in ("informational", "api_error", "error", "warning") and content:
            self.add_system(ts, ANSI_RE.sub("", content), level="warn" if st != "informational" else "info")
