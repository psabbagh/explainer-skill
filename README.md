# Explainer

**Ask how something technical works, and instead of a wall of text you get a working machine
you can click around in.** One web page with a diagram of the thing: click any part to see
what it does, press Play or Next to watch it run step by step.

## 1. Install it

**Claude Code.** Open your computer's terminal and run these two commands, one at a time:

```bash
claude plugin marketplace add psabbagh/explainer-skill
```

```bash
claude plugin install explainer@explainer-skill
```

You can also type the same two lines inside Claude Code, starting with `/plugin` instead of
`claude plugin`.

**Codex.** In your terminal:

```bash
codex plugin marketplace add psabbagh/explainer-skill
```

```bash
codex plugin add explainer@explainer-skill
```

Then start a new Claude Code or Codex session so it picks up the skill.

## 2. Paste this first

```text
Show me how DNS finds a website.
```

Or anything else: *Show me how a hash table works*, *Explain the TLS handshake as something I
can click around in*, *Use the explainer on how a car's gearbox works*.

Start with "show me how", ask for something you can click around in, or name the explainer. In
Claude Code, a plain "explain X" is often answered in text without it; type `/explainer` if that
happens.

## What happens

1. It picks the parts a beginner would name and the steps of what happens, in order.
2. It draws the diagram and builds one HTML file from a tested template: no install, no
   Node, no 3D, nothing loaded from the internet. It works offline and you can send it to
   anyone.
3. A check runs before you see it: one file with nothing loaded from elsewhere, at least 3
   clickable parts that each say what they do, a step-through, and short text beside the
   diagram. A page that fails is fixed and built again.
4. It saves the page in `~/explainers/` (set `EXPLAINER_DIR` to change it) and opens it in
   your browser.

## Works in

| Where | Status |
|---|---|
| Claude Code | Tested: built a TLS handshake explainer that passed the check, opened it in the browser; parts and Play clicked |
| Codex | Tested: the same page and check; its default sandbox cannot open the browser, so it gives you the file to open |
| Claude apps | Not tested yet |
| ChatGPT | Not tested yet |

## What it needs

- Claude Code (a paid Claude plan) or Codex (a ChatGPT plan that includes it).
- Python 3.9 or later and a web browser. Nothing else to install.
- No API keys and no accounts.

## Uninstall

```bash
claude plugin uninstall explainer@explainer-skill
```

```bash
codex plugin remove explainer@explainer-skill
```

## For developers

The skill is in [`skills/explainer/`](skills/explainer/). Tests use only the standard library:

```bash
python3 -m unittest discover -s skills/explainer/tests
```

```bash
python3 -m unittest discover -s tests
```

## License

MIT. See [LICENSE](LICENSE).
