#!/usr/bin/env python3
"""explainer: builds one self-contained HTML page that explains a technical thing as a diagram you
can click around in, checks it, and opens it in the browser.

Python 3.9+, standard library only, no network.

    build SPEC.json [--out PAGE.html] [--no-open]   build from a spec, check, then open
    check PAGE.html                                  check any page against the rules below
    open PAGE.html                                   check, then open

The spec (JSON):
    {"title": "...", "intro": "one or two sentences",
     "svg": "<svg viewBox=...> ... <g data-part=\"cpu\"> ... </g> ... </svg>",
     "parts": {"cpu": {"name": "CPU", "info": "what it does, one or two short sentences"}, ...},
     "steps": [{"part": "cpu", "text": "what happens at this step"},
               {"parts": ["cpu", "ram"], "text": "..."}],
     "delay": 2200}

Pages go to $EXPLAINER_DIR (default ~/explainers) unless --out says otherwise.

The check (a page that fails is not opened):
    - one file: nothing loaded from the web or from another file, no fetch, no 3D
    - at least 3 clickable parts, each with a name and a short explanation, and a click handler
    - a step-through: Next and Back or Play buttons, at least 2 steps, each naming parts that exist
    - text kept short beside the diagram
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import unicodedata
import webbrowser
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "assets", "template.html")

MIN_PARTS, MIN_STEPS = 3, 2
INFO_MAX_WORDS, STEP_MAX_WORDS, INTRO_MAX_WORDS, PAGE_TEXT_MAX_WORDS = 40, 45, 40, 120
MAX_BYTES = 2_000_000

URL_ATTRS = {"src", "href", "xlink:href", "poster", "data", "action", "srcset", "background", "formaction"}
# Checked against the page's own code (scripts that are not data), not its words: a page about
# WebSockets may say "WebSocket" in a part's explanation.
FORBIDDEN_CODE = [
    (r"\bfetch\s*\(", "fetch()"),
    (r"XMLHttpRequest", "XMLHttpRequest"),
    (r"\bWebSocket\b", "a WebSocket"),
    (r"\bEventSource\b", "an EventSource"),
    (r"\bimport\s*\(", "a dynamic import()"),
    (r"sendBeacon", "navigator.sendBeacon"),
    (r"webgl", "WebGL (3D)"),
    (r"\bTHREE\.", "three.js (3D)"),
    (r"requestAdapter|webgpu", "WebGPU (3D)"),
]
# Checked against the markup and styles with every script removed.
FORBIDDEN_MARKUP = [
    (r"@import", "a CSS @import"),
    (r"url\(\s*['\"]?\s*(?!data:|#)[^)'\"\s]", "a CSS url() that loads a file"),
    (r"<\s*(iframe|object|embed|model-viewer)\b", "an embedded frame or object"),
    (r"<\s*link\b[^>]*rel\s*=\s*['\"]?(stylesheet|preload|modulepreload|prefetch|import)", "a <link> that loads a file"),
]
SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)


class ExplainerError(Exception):
    pass


def words(text: str) -> int:
    return len(re.findall(r"[\w'’-]+", text))


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60].strip("-") or "explainer"


# ---------------------------------------------------------------- reading a page

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.loads = []          # (tag, attr, value) that pull another file or the web
        self.parts = []          # data-part ids in document order
        self.actions = set()     # data-action values on buttons
        self.inline_handlers = []
        self.scripts = []        # (attrs, text)
        self.has_svg = False
        self.has_viewport = False
        self.text = []           # visible text outside svg/script/style
        self._stack = []
        self._script_attrs = None
        self._script_buf = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "svg":
            self.has_svg = True
        if tag == "meta" and a.get("name", "").lower() == "viewport":
            self.has_viewport = True
        for k, v in a.items():
            if k in URL_ATTRS and v.strip():
                val = v.strip().lower()
                if tag == "a" and k == "href" and (val.startswith("http") or val.startswith("#") or val.startswith("mailto:")):
                    continue  # a link the reader may follow is not something the page loads
                if val.startswith("#") or val.startswith("data:"):
                    continue
                self.loads.append((tag, k, v.strip()))
            if k.startswith("on"):
                self.inline_handlers.append((tag, k))
        if "data-part" in a:
            self.parts.append(a["data-part"])
        if "data-action" in a and tag == "button":
            self.actions.add(a["data-action"])
        if tag not in ("br", "img", "meta", "link", "input", "hr", "path", "rect", "circle", "line",
                       "ellipse", "polygon", "polyline", "use", "stop"):
            self._stack.append(tag)
        if tag == "script":
            self._script_attrs, self._script_buf = a, []

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()

    def handle_endtag(self, tag):
        if tag == "script" and self._script_attrs is not None:
            self.scripts.append((self._script_attrs, "".join(self._script_buf)))
            self._script_attrs = None
        if tag in self._stack:
            while self._stack:
                if self._stack.pop() == tag:
                    break

    def handle_data(self, data):
        if self._script_attrs is not None:
            self._script_buf.append(data)
            return
        if any(t in ("svg", "style", "title", "head") for t in self._stack):
            return
        if data.strip():
            self.text.append(data.strip())


def explainer_data(page: Page):
    for attrs, text in page.scripts:
        if attrs.get("id") == "explainer-data":
            try:
                return json.loads(text)
            except ValueError as e:
                raise ExplainerError("the explainer data is not valid JSON: %s" % e)
    return None


def check_html(source: str) -> list:
    """Problems with a page, empty when it passes."""
    problems = []
    if len(source.encode("utf-8")) > MAX_BYTES:
        problems.append("the page is over %d bytes" % MAX_BYTES)
    page = Page()
    page.feed(source)
    page.close()
    # one file, nothing from the web
    for tag, attr, val in page.loads:
        problems.append("<%s %s=%r> loads another file or the web; inline it or drop it" % (tag, attr, val[:80]))
    code = "\n".join(body for attrs, body in SCRIPT_RE.findall(source) if "application/json" not in attrs.lower())
    markup = SCRIPT_RE.sub("", source)
    for pattern, what in FORBIDDEN_CODE:
        if re.search(pattern, code, re.I):
            problems.append("uses %s; the page must work offline as one file with no 3D" % what)
    for pattern, what in FORBIDDEN_MARKUP:
        if re.search(pattern, markup, re.I):
            problems.append("uses %s; the page must work offline as one file with no 3D" % what)
    # the diagram and its parts
    if not page.has_svg:
        problems.append("there is no <svg> diagram")
    ids = list(dict.fromkeys(page.parts))
    if len(ids) < MIN_PARTS:
        problems.append("only %d clickable parts (data-part); at least %d" % (len(ids), MIN_PARTS))
    try:
        data = explainer_data(page)
    except ExplainerError as e:
        return problems + [str(e)]
    if data is None:
        return problems + ["no <script type=\"application/json\" id=\"explainer-data\"> with the parts and steps"]
    parts = data.get("parts") or {}
    for pid in ids:
        p = parts.get(pid)
        if not p or not str(p.get("name", "")).strip() or not str(p.get("info", "")).strip():
            problems.append("part %r has no name and explanation to show when clicked" % pid)
        elif words(p["info"]) > INFO_MAX_WORDS:
            problems.append("part %r's explanation is %d words; keep it to %d" % (pid, words(p["info"]), INFO_MAX_WORDS))
    for pid in parts:
        if pid not in ids:
            problems.append("part %r is described but nothing in the diagram has data-part=%r" % (pid, pid))
    code = "\n".join(t for a, t in page.scripts if a.get("type", "text/javascript") in ("", "text/javascript", "module"))
    if not (re.search(r"addEventListener\(\s*['\"]click['\"]", code) and "data-part" in code):
        problems.append("no click handler on the [data-part] elements")
    # the step-through
    steps = data.get("steps") or []
    if len(steps) < MIN_STEPS:
        problems.append("only %d steps; a step-through needs at least %d" % (len(steps), MIN_STEPS))
    for i, s in enumerate(steps, 1):
        named = s.get("parts") or ([s["part"]] if s.get("part") else [])
        if not named:
            problems.append("step %d names no part to light up" % i)
        for pid in named:
            if pid not in ids:
                problems.append("step %d lights up %r, which is not in the diagram" % (i, pid))
        if not str(s.get("text", "")).strip():
            problems.append("step %d has no text" % i)
        elif words(s["text"]) > STEP_MAX_WORDS:
            problems.append("step %d is %d words; keep it to %d" % (i, words(s["text"]), STEP_MAX_WORDS))
    if "next" not in page.actions or not ({"play", "prev"} & page.actions):
        problems.append("the step-through needs a Next button and a Back or Play button (data-action)")
    elif not re.search(r"data-action=\\?[\"']?next", code):
        problems.append("the Next button has no handler")
    # text kept short beside the diagram
    total = sum(words(t) for t in page.text)
    if total > PAGE_TEXT_MAX_WORDS:
        problems.append("%d words of text around the diagram; keep it to %d and put the rest in the parts"
                        % (total, PAGE_TEXT_MAX_WORDS))
    if not page.has_viewport:
        problems.append("no viewport meta tag, so it will not fit a phone")
    return problems


# ---------------------------------------------------------------- building

def build_html(spec: dict) -> str:
    for key in ("title", "svg", "parts", "steps"):
        if not spec.get(key):
            raise ExplainerError("the spec has no %r" % key)
    svg = spec["svg"].strip()
    if not re.match(r"<svg\b", svg, re.I) or not svg.lower().endswith("</svg>"):
        raise ExplainerError("'svg' must be one <svg>...</svg> element")
    if re.search(r"<\s*script|\son\w+\s*=", svg, re.I):
        raise ExplainerError("the svg may not contain scripts or on...= handlers; the page adds the clicks")
    intro = spec.get("intro", "")
    if words(intro) > INTRO_MAX_WORDS:
        raise ExplainerError("the intro is %d words; keep it to %d" % (words(intro), INTRO_MAX_WORDS))
    data = {"parts": spec["parts"], "steps": spec["steps"], "delay": int(spec.get("delay", 2200))}
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    with open(TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()
    return (tpl.replace("{{TITLE}}", html.escape(spec["title"]))
               .replace("{{INTRO}}", html.escape(intro))
               .replace("{{SVG}}", svg)
               .replace("{{DATA}}", blob))


def out_dir() -> str:
    return os.path.abspath(os.path.expanduser(os.environ.get("EXPLAINER_DIR") or "~/explainers"))


def open_in_browser(path: str) -> None:
    if os.environ.get("EXPLAINER_NO_OPEN"):
        print("Not opened (EXPLAINER_NO_OPEN is set): %s" % path)
        return
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", path], check=True)
        elif sys.platform.startswith("linux"):
            subprocess.run(["xdg-open", path], check=True)
        else:
            webbrowser.open("file://" + path)
        print("Opened in the browser: %s" % path)
    except (OSError, subprocess.CalledProcessError) as e:
        print("Could not open the browser (%s). Open this file yourself: %s" % (e, path))


def report(path: str, problems: list) -> bool:
    if problems:
        print("FAIL %s" % path)
        for p in problems:
            print("- " + p)
        return False
    print("PASS %s" % path)
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build, check and open a clickable explainer page.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("spec"); b.add_argument("--out"); b.add_argument("--no-open", action="store_true")
    sub.add_parser("check").add_argument("page")
    sub.add_parser("open").add_argument("page")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "build":
            with open(a.spec, encoding="utf-8") as f:
                spec = json.load(f)
            page = build_html(spec)
            path = os.path.abspath(os.path.expanduser(a.out or os.path.join(out_dir(), slugify(spec["title"]) + ".html")))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(page)
            if not report(path, check_html(page)):
                print("Not opened: fix the spec and build again.")
                return 1
            if not a.no_open:
                open_in_browser(path)
            return 0
        path = os.path.abspath(os.path.expanduser(a.page))
        with open(path, encoding="utf-8") as f:
            ok = report(path, check_html(f.read()))
        if a.cmd == "open":
            if not ok:
                print("Not opened: fix the page first.")
                return 1
            open_in_browser(path)
        return 0 if ok else 1
    except (ExplainerError, OSError, ValueError) as e:
        print("explainer: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
