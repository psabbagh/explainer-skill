"""explainer.py: the built page passes its own check, and the check fails pages that load from the web,
use 3D, lack clickable parts or a step-through, or carry walls of text. Offline.
Run: python3 -m unittest discover explainer/tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / "scripts" / "explainer.py"
SPEC = Path(__file__).resolve().parent / "fixtures" / "dns.json"
sys.path.insert(0, str(SCRIPT.parent))
import explainer as E  # noqa: E402


def spec():
    return json.loads(SPEC.read_text(encoding="utf-8"))


def page(**changes):
    s = spec()
    s.update(changes)
    return E.build_html(s)


class GoodPage(unittest.TestCase):
    def test_built_page_passes(self):
        self.assertEqual(E.check_html(page()), [])

    def test_template_has_no_web_address_beyond_the_svg_namespace(self):
        tpl = (SKILL / "assets" / "template.html").read_text(encoding="utf-8")
        self.assertNotIn("http", tpl)


class Fails(unittest.TestCase):
    def assertFails(self, html, words):
        problems = E.check_html(html)
        self.assertTrue(any(words in p for p in problems), problems)

    def test_script_from_the_web(self):
        self.assertFails(page().replace("</head>", '<script src="https://cdn.example/d3.js"></script></head>'),
                         "loads another file")

    def test_local_file_is_a_second_file(self):
        self.assertFails(page().replace("</head>", '<script src="app.js"></script></head>'), "loads another file")

    def test_stylesheet_font_and_image(self):
        self.assertFails(page().replace("</head>", '<link rel="stylesheet" href="https://fonts.example/a.css"></head>'),
                         "<link>")
        self.assertFails(page().replace("</style>", "@import 'x.css';</style>"), "@import")
        self.assertFails(page().replace("</style>", "body{background:url(https://x.example/a.png)}</style>"), "url()")
        svg = spec()["svg"].replace("</svg>", '<image href="https://x.example/a.png"/></svg>')
        self.assertFails(page(svg=svg), "loads another file")

    def test_fetch_and_3d(self):
        self.assertFails(page().replace("})();", "fetch('/data');})();"), "fetch()")
        self.assertFails(page().replace("})();", "c.getContext('webgl');})();"), "WebGL")
        self.assertFails(page().replace("})();", "new THREE.Scene();})();"), "three.js")

    def test_words_about_the_web_in_the_content_are_fine(self):
        s = spec()
        s["parts"]["auth"]["info"] = "A WebSocket keeps the connection open; WebGL draws in 3D; fetch() asks."
        s["steps"][0]["text"] = "An <iframe> or @import is not used here."
        self.assertEqual(E.check_html(E.build_html(s)), [])
        self.assertFails(E.build_html(s).replace("})();", "new WebSocket('wss://x');})();"), "WebSocket")

    def test_a_plain_link_is_fine(self):
        self.assertEqual(E.check_html(page().replace("</main>", '<a href="https://example.com">source</a></main>')), [])

    def test_too_few_parts(self):
        s = spec()
        for pid in ("root", "tld", "auth"):
            s["svg"] = s["svg"].replace('data-part="%s"' % pid, "")
            del s["parts"][pid]
        s["steps"] = [{"part": "browser", "text": "a"}, {"part": "resolver", "text": "b"}]
        self.assertFails(E.build_html(s), "clickable parts")

    def test_part_without_explanation(self):
        s = spec()
        del s["parts"]["auth"]
        self.assertFails(E.build_html(s), "no name and explanation")

    def test_long_explanation(self):
        s = spec()
        s["parts"]["auth"]["info"] = "word " * 60
        self.assertFails(E.build_html(s), "keep it to")

    def test_no_click_handler(self):
        self.assertFails(page().replace('addEventListener("click", function (e) { e.stopPropagation(); showPart',
                                        'addEventListener("dblclick", function (e) { showPart')
                         .replace('"data-part"', '"x"').replace("[data-part]", "[x]"), "click handler")

    def test_no_step_through(self):
        self.assertFails(page(steps=[{"part": "browser", "text": "only one"}]), "at least 2")
        self.assertFails(page().replace('data-action="next"', 'data-action="nope"'), "Next button")

    def test_step_names_a_missing_part(self):
        self.assertFails(page(steps=[{"part": "browser", "text": "a"}, {"part": "ghost", "text": "b"}]), "ghost")

    def test_wall_of_text(self):
        wall = "<p>" + "This is a long paragraph of explanation. " * 30 + "</p>"
        self.assertFails(page().replace("</main>", wall + "</main>"), "words of text around the diagram")

    def test_build_refuses_scripts_inside_the_svg_and_a_long_intro(self):
        with self.assertRaises(E.ExplainerError):
            E.build_html(dict(spec(), svg=spec()["svg"].replace("</svg>", "<script>alert(1)</script></svg>")))
        with self.assertRaises(E.ExplainerError):
            E.build_html(dict(spec(), svg=spec()["svg"].replace("<g data-part", '<g onclick="x()" data-part', 1)))
        with self.assertRaises(E.ExplainerError):
            E.build_html(dict(spec(), intro="word " * 50))

    def test_data_cannot_close_the_script_tag(self):
        s = spec()
        s["parts"]["auth"]["info"] = "Ends with </script> on purpose."
        html = E.build_html(s)
        self.assertEqual(html.count("</script>"), 2)
        self.assertEqual(E.check_html(html), [])


class CommandLine(unittest.TestCase):
    def test_build_writes_checks_and_does_not_open_in_tests(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, EXPLAINER_DIR=d, EXPLAINER_NO_OPEN="1")
            r = subprocess.run([sys.executable, str(SCRIPT), "build", str(SPEC)], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            out = os.path.join(d, "how-dns-finds-a-website.html")
            self.assertIn("PASS", r.stdout)
            self.assertTrue(os.path.exists(out))
            bad = os.path.join(d, "bad.html")
            Path(bad).write_text(Path(out).read_text(encoding="utf-8").replace(
                "</head>", '<script src="https://x.example/a.js"></script></head>'), encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPT), "open", bad], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("Not opened", r.stdout)


class Metadata(unittest.TestCase):
    def test_frontmatter_and_openai_yaml(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: explainer\n"))
        y = (SKILL / "agents" / "openai.yaml").read_text(encoding="utf-8")
        self.assertIn("$explainer", y)
        short = [l for l in y.splitlines() if "short_description" in l][0].split('"')[1]
        self.assertTrue(25 <= len(short) <= 64, short)


if __name__ == "__main__":
    unittest.main()
