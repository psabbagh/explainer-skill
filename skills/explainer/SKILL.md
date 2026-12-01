---
name: explainer
description: Explain something technical as a working machine you can click around in instead of a wall of text. Builds one self-contained web page (no install, nothing loaded from the internet) with a diagram whose parts each say what they do when clicked, and a Play and step-through that shows how it runs, checks the page, saves it and opens it in the browser. Use when someone asks to explain, visualize or show how something works (an algorithm, a protocol, a system, an engine, a network, a piece of code, an architecture), says "explain it like a diagram", "show me how X works", "I don't get how X works", or wants an interactive explainer, even if they don't say "explainer".
argument-hint: "[the thing to explain]"
---

# explainer

Turns "how does X work?" into a page with a diagram of X: click any part to see what it does, press Play or Next to watch it run step by step. You decide what the parts and steps are and draw the diagram; `scripts/explainer.py` builds the page from a tested template, checks it, and opens it only when it passes.

Run commands as `python3 <skill dir>/scripts/explainer.py ...`.

## 1. Plan the machine

Before drawing, decide in a few lines:

- **The parts**: 4 to 9 things a beginner would name (a CPU, a cache, a resolver). Each gets a short id (`cache`), a name, and one or two sentences on what it does, in plain words, at most 40 words.
- **The run**: 4 to 10 steps of what happens, in order. Each step lights up one or more parts and says what happens, at most 45 words.
- **The intro**: one or two sentences, at most 40 words: what the thing is for.

If the question is too vague to pick parts ("explain computers"), ask one question to narrow it.

## 2. Draw the diagram

Write one `<svg viewBox="...">` with each part as a `<g data-part="<id>">` holding its shape and its label. Keep it readable: labels inside or beside shapes, arrows (lines with a marker) for what flows where, roughly left to right or top to bottom in the order of the run, 600 to 900 units wide. No `<script>`, no `on...=` attributes, no `<image>` from the web, no fonts: the page adds the clicks and the styles. The diagram sits on a white canvas in light and dark mode alike, so use light fills for shapes and leave text without a `fill` (it is drawn dark).

## 3. Build, check, open

Write the spec to a file:

```json
{"title": "How DNS finds a website", "intro": "...", "svg": "<svg ...>...</svg>",
 "parts": {"resolver": {"name": "Resolver", "info": "..."}},
 "steps": [{"part": "browser", "text": "..."}, {"parts": ["resolver", "browser"], "text": "..."}]}
```

```bash
python3 <skill dir>/scripts/explainer.py build spec.json
```

It writes `~/explainers/<title>.html` (or `$EXPLAINER_DIR`, or `--out`), checks it, and opens it in the browser only if it passes:

- one file, nothing loaded from the web or another file, no fetch, no 3D;
- at least 3 clickable parts, each with a name and a short explanation, and a click handler on them;
- a step-through: Next with Back and Play, at least 2 steps, each lighting parts that exist;
- at most 120 words of text around the diagram, so the explaining happens in the parts and steps.

On `FAIL`, fix what it lists in the spec and build again. Never show the person a page that failed. If you change the page by hand afterwards, run `explainer.py check page.html` (or `open page.html`, which checks first).

If the browser cannot be opened from here (a sandbox, a remote machine), `build` says so; give the person the file path to open.

## 4. Hand it over

Tell them in two or three lines: where the file is, that they can click any part, and that Play runs it. Do not repeat the explanations in the chat; that is the wall of text the page replaces. Offer one follow-up: zoom into one part as its own explainer.
