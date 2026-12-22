"""Tests for the page checker."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit


VIEWPORT = '<meta name="viewport" content="width=device-width">'


def stylesheet(css):
    return f"<style>{css}</style>"


def page(css="", content=""):
    return f'<html lang="en"><head><title>Sample</title>{VIEWPORT}{stylesheet(css)}</head>{content}</html>'


def check(number, source, profile="page", **options):
    return audit.audit(source, "fixture.html", profile, **options)["checks"][number - 1]


class AuditChecks(unittest.TestCase):
    def assert_check(self, number, level, source, count=None, **options):
        outcome = check(number, source, **options)
        self.assertEqual(outcome["level"], level, outcome)
        if count is not None:
            self.assertEqual(outcome["count"], count, outcome)
        return outcome

    def test_c01_raw_colors_and_thresholds(self):
        clean = stylesheet("""
          :root { --token: #0B0E15; --channels: 0 0 0; }
          #abc { color: rgb(var(--ink-rgb) / 0.12); border-color: var(--ink, #fff); }
          .note { color: rgb(var(--ink-rgb) / var(--alpha)); content: "#abc"; }
          .callout { color: rgb(calc(var(--channel) * 2) var(--g) var(--b)); }
        """) + """
          <svg id="fff"><path fill="url(#g)" stroke="currentColor"/></svg>
          <a href="#top">Back</a>
        """
        self.assert_check(1, "PASS", clean, 0)
        three = clean + stylesheet("p { color: #fff }") + """
          <svg><path fill="#0D9488"></path></svg><p style="color: hsl(0 0% 70%)">Text</p>
        """
        self.assert_check(1, "WARN", three, 3)
        eleven = stylesheet("p { color: #fff; }" * 11)
        self.assert_check(1, "WARN", eleven, 11)
        self.assert_check(1, "WARN", eleven, 11, max_raw_colors=11)
        self.assertIn("The limit is 10.",
                      self.assert_check(1, "FAIL", eleven, 11, max_raw_colors=10)["summary"])
        self.assert_check(1, "FAIL", three, 3, max_raw_colors=0)
        self.assert_check(1, "PASS", clean, 0, max_raw_colors=0)
        self.assert_check(1, "WARN", stylesheet("p { color: rgb(10 0 var(--blue)); }"), 1)
        self.assert_check(1, "WARN", stylesheet("p { background: linear-gradient(#aabbccdd, #aabb); }"), 2)

    def test_c02_named_color_values(self):
        clean = """
        <style>/* .x { color: black; } */
          :root { --ink: rebeccapurple; } .white { color: currentColor; content: "red"; }
          .note { background: url(/blue); color: var(--black, white); }
        </style>
        <p class="red">White</p>
        """
        self.assert_check(2, "PASS", clean, 0)
        finding = clean + """
        <style>.note { box-shadow: 0 0 2px DarkSlateGrey; }</style>
        <svg><path stroke="tomato"/></svg><p style="color: cornflowerblue">Text</p>
        """
        self.assert_check(2, "WARN", finding, 3)

    def test_c03_theme_treatments(self):
        base = ":root { --ink: #111; }"
        self.assert_check(3, "INFO", stylesheet("p { color: #fff; }"), 0)
        self.assert_check(3, "WARN", stylesheet(base), 1)
        self.assert_check(3, "PASS", stylesheet(base + '[data-theme="light"] { --ink: #222; }'), 0)
        mixed = stylesheet(base + """
        @media screen and (prefers-color-scheme: dark) {
          html {
            --ink: #eee;
            color: #fff;
          }
        }
        """)
        outcome = self.assert_check(3, "WARN", mixed, 1)
        self.assertEqual(outcome["examples"], [{"line": 5, "snippet": "color: #fff"}])

    def test_c04_same_theme_token_coverage(self):
        dark_media = "@media (prefers-color-scheme: dark) { :root { --ink: #fff; --tone: 1; } }"
        light_selector = "[data-theme=light] { --ink: #111; }"
        dark_selector = "[data-theme='dark'] { --ink: #eee; --tone: 2; }"
        self.assert_check(4, "PASS", stylesheet(dark_media), 0)
        self.assert_check(4, "PASS", stylesheet(dark_media + light_selector), 0)
        self.assert_check(4, "PASS", stylesheet(dark_media + dark_selector), 0)
        unequal = stylesheet(dark_media + '\n[data-theme="dark"] { --ink: #eee; --paper: #000; }')
        result = self.assert_check(4, "WARN", unequal, 2)
        self.assertEqual([example["snippet"] for example in result["examples"]], [
            "dark: --tone missing from [data-theme]",
            "dark: --paper missing from @media",
        ])
        both = unequal + stylesheet(
            light_selector + "@media (prefers-color-scheme: light) { :root { --tone: 2; } }"
        )
        self.assert_check(4, "WARN", both, 4)

    def test_c05_small_font_by_unit(self):
        safe = stylesheet("p { font-size: 11px } i { font-size: 0.6875em } b { font-size: 8.5pt }")
        self.assert_check(5, "PASS", safe + '<p style="font-size: 80%">Text</p>', 0)
        small = stylesheet("p { font-size: 10.5px } i { font-size: .6rem } b { font-size: 8pt }")
        outcome = self.assert_check(5, "WARN", small + '<p style="font-size:  .5EM !important">Text</p>', 4)
        self.assertEqual(outcome["examples"][-1]["snippet"], "font-size: .5EM")

    def test_c06_type_scale_has_info_with_and_without_sizes(self):
        empty = self.assert_check(6, "INFO", stylesheet("p { line-height: 14px }"), 0)
        self.assertEqual(empty["summary"], "0 distinct font sizes:")
        css = "p { font-size: 12PX } i { font-size: 12px } b { font-size: 1rem }"
        sized = self.assert_check(6, "INFO", stylesheet(css) + '<p style="font-size: 11px">Text</p>', 3)
        self.assertEqual(sized["summary"], "3 distinct font sizes: 11px, 12px, 1rem")
        many = stylesheet("".join(f".a{i}{{font-size:{i}px}}" for i in range(10, 40)))
        self.assertEqual(self.assert_check(6, "INFO", many, 30)["summary"].count(", "), 19)

    def test_c07_entities_attributes_and_hidden_text(self):
        clean = """
        <script>const message = "—";</script><style>/* — */</style><!-- — -->
        <noscript>—</noscript><template><p>—</p></template>
        <svg><defs><text>—</text></defs></svg><meta name="robots" content="—">
        """
        self.assert_check(7, "SKIP", "<p>A &mdash; B</p>", 0)
        self.assert_check(7, "PASS", clean, 0, no_em_dashes=True)
        result = self.assert_check(7, "FAIL", clean + """
        <p>A &mdash; B</p>
        <img alt="First
        line &#x2014; last">
        <title>Sample &#8212; page</title>
        <meta name="description" content="Context &mdash; text">
        """, 4, no_em_dashes=True)
        self.assertEqual([item["line"] for item in result["examples"]], [6, 8, 9, 10])
        self.assertIn("A — B", result["examples"][0]["snippet"])

    def test_c08_sparkle_identifiers_svg_title_and_characters(self):
        icon = '<span class="icon-sparkles">Icon</span>'
        self.assert_check(8, "SKIP", icon, 0)
        self.assert_check(8, "PASS", '<p class="starbursts">A sparkling view</p><!-- ✨ -->', 0,
                          no_sparkles=True)
        self.assert_check(8, "FAIL", icon, 1, no_sparkles=True)
        html = """
        <svg><defs><symbol id="quiet"><title>Starburst</title></symbol></defs>
        <use href="#icon_TWINKLE"/></svg><span aria-label="&#x1F31F;">Light</span>
        """
        self.assert_check(8, "FAIL", html, 3, no_sparkles=True)

    def test_c09_placeholders_and_case(self):
        self.assert_check(9, "PASS", """
        <p>Today todo tbd fixme xxx accountant Acmeology</p>
        <script>TODO</script><template>example.com</template><span title="John Doe">Name</span>
        """, 0)
        self.assert_check(9, "PASS", "<p>Acme, hello@example.com</p>", 0)
        self.assert_check(9, "FAIL", "<p>Acme, hello@example.com</p>", 2, strict_placeholders=True)
        placeholders = """
        <p>Lorem Ipsum, DOLOR SIT AMET, TODO, TBD, FIXME, xx%, XXX, $x,
        John Doe, Jane Doe, aCME, EXAMPLE.com, YourCompany, Placeholder text</p>
        """
        self.assert_check(9, "FAIL", placeholders, 12)
        self.assert_check(9, "FAIL", placeholders, 14, strict_placeholders=True)

    def test_c10_motion_and_hidden_restore(self):
        keyframes = "@keyframes spin { to { transform: rotate(360deg) } }"
        animated = ".a{animation:spin 2s infinite}"
        reduced = "@media (prefers-reduced-motion: reduce){.a{animation:none}}"
        guarded = "@media (prefers-reduced-motion:no-preference)"
        self.assert_check(10, "PASS", stylesheet("p { opacity: 0 }"), 0)
        self.assert_check(10, "PASS", stylesheet(keyframes), 0)
        result = self.assert_check(10, "FAIL", stylesheet(animated + keyframes), 1)
        self.assertEqual(result["examples"][0]["snippet"], "animation: spin 2s infinite")
        self.assert_check(10, "PASS", stylesheet(animated + keyframes + reduced), 0)
        self.assert_check(10, "PASS", stylesheet(keyframes + guarded + "{" + animated + "}"), 0)
        self.assert_check(10, "PASS", stylesheet("p { transition: opacity 1s }"), 0)
        self.assert_check(10, "PASS", stylesheet(".a{animation:none;animation-name:NONE}"), 0)
        self.assert_check(10, "FAIL", stylesheet(".a{animation-name:spin}"), 1)

        hidden = ".b{opacity:0;animation:fade 1s forwards}"
        result = self.assert_check(10, "WARN", stylesheet(hidden + reduced), 1)
        self.assertEqual(result["examples"][0]["snippet"], "opacity: 0")
        self.assert_check(10, "PASS", stylesheet(guarded + "{" + hidden + "}"), 0)
        self.assert_check(10, "FAIL", stylesheet(hidden), 1)

        restore = "@media (prefers-reduced-motion: reduce){.b{opacity:1;animation:none}}"
        self.assert_check(10, "PASS", stylesheet(hidden + restore), 0)
        self.assert_check(10, "WARN", stylesheet(hidden + restore.replace("opacity:1;", "")), 1)
        self.assert_check(10, "WARN", stylesheet(hidden.replace(".b", ".b, .clue") + restore), 1)

    def test_c11_phone_fit(self):
        self.assert_check(11, "WARN", "<p>Hi</p>", 1)
        self.assert_check(11, "WARN", page("body{overflow-x:hidden}"), 1)
        self.assert_check(11, "WARN", page(".card{width:600px}"), 1)
        self.assert_check(11, "PASS", page(".card{width:600px;max-width:100%}"), 0)
        self.assert_check(11, "PASS", page("@media (min-width: 900px){.card{width:600px}}"), 0)
        self.assert_check(11, "WARN", page(".card{--width:600px;min-width:376px}",
                                          '<div style="width: 600px; max-width: 100%">Wide</div>'), 2)
        self.assert_check(11, "PASS", page(".body{overflow:hidden}.card{width:375px}"), 0)

    def test_c12_icon_strokes_and_reused_symbols(self):
        first = '<svg viewBox="0 0 24 24" stroke-width="1.5"><path stroke-width="2"/></svg>'
        chart = '<svg viewBox="0 0 600 300" stroke-width="4"><path stroke-width="3"/></svg>'
        second = '<svg viewBox="0 0 24 24" stroke-width="2"></svg>'
        self.assert_check(12, "PASS", first + chart, 0)
        result = self.assert_check(12, "WARN", first + chart + second, 2)
        self.assertIn("24x24 1.5 (1), 2 (1)", result["summary"])
        mixed = '<svg viewBox="0,0,20,20"><g><path stroke-width="1"/><path stroke-width="2"/></g></svg>'
        self.assertIn("20x20 mixed (1)", self.assert_check(12, "WARN", mixed, 1)["summary"])
        library = """
        <svg><defs>
          <symbol id="used" viewBox="0 0 16 16"><path stroke-width="1"/></symbol>
          <symbol id="unused" viewBox="0 0 16 16"><path stroke-width="4"/></symbol>
        </defs></svg>
        <svg viewBox="0 0 16 16"><use href="#used"/></svg>
        <svg viewBox="0 0 16 16"><use href="#used"/></svg>
        """
        self.assert_check(12, "PASS", library, 0)
        third = '<svg viewBox="0 0 16 16"><path stroke-width="2"/></svg>'
        self.assert_check(12, "WARN", library + third, 2)

    def test_c13_tabular_numbers(self):
        labels = "".join(f"<span>{i % 9 + 1}</span>" for i in range(20))
        self.assert_check(13, "PASS", labels, 0)
        values = (" $1,000.05 ", "38%", "+17", "-15", "30x", "11k", "2.4M", "1,204")
        numbers = "".join(f"<span>{value}</span>" for value in values)
        self.assert_check(13, "PASS", numbers.replace("<span>1,204</span>", "<span>Value 1,204</span>"), 0)
        self.assert_check(13, "PASS", numbers.replace("<span>1,204</span>", "<span>$7</span>") + labels, 0)
        self.assert_check(13, "WARN", numbers, 8)
        for declaration in ('font-feature-settings: "tnum"', "font-variant: tabular-nums",
                            "font-variant-numeric: tabular-nums"):
            with self.subTest(declaration=declaration):
                self.assert_check(13, "PASS", numbers + stylesheet(f"body {{ {declaration} }}"), 0)
        hidden = "<svg><defs><text>12</text></defs></svg>"
        self.assert_check(13, "PASS", numbers.replace("<span>1,204</span>", hidden), 0)

    def test_c14_external_requests_and_query_redaction(self):
        clean = """
        <a href="https://example.org">Site</a><link href="https://skip.test">
        <link rel="canonical" href="//skip.test"><img src="local.png" alt="">
        <img src="data:image/png;base64,AAAA" alt=""><link rel="stylesheet" href="/app.css">
        <style>/* @import "https://skip.test/a"; */ p { content: "url(https://skip.test)"; }</style>
        """
        self.assert_check(14, "PASS", clean, 0)
        google = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter">'
        outcome = self.assert_check(14, "WARN", google, 1)
        self.assertIn("fonts.googleapis.com", outcome["summary"])
        self.assertEqual(outcome["examples"], [{"line": 1, "snippet": "https://fonts.googleapis.com/css2?…"}])
        external = """
        <script src="//a.test/a.js"></script><link rel="alternate preload" href="https://a.test/a">
        <img src="https://b.test/image" alt=""><iframe src="https://a.test/frame"></iframe>
        <video src="//a.test/video"><source src="//a.test/source"></video><audio src="//a.test/audio">
        </audio><style>
        @import "//c.test/file.css?q=secret";
        @import url(https://c.test/second.css);
        @font-face { src: url("https://d.test/font.woff2") format("woff2"); }
        .element { background: url(//e.test/bg.png); }
        </style><p style="background-image: url('https://f.test/p.jpg')">Hi</p>
        """
        outcome = self.assert_check(14, "WARN", external, 12)
        self.assertIn("a.test, b.test, c.test, d.test, e.test, f.test", outcome["summary"])
        self.assertNotIn("secret", json.dumps(outcome))
        self.assert_check(14, "WARN", '<img src="https://[bad" alt="">', 1)

    def test_c15_names_for_images_and_controls(self):
        self.assert_check(15, "WARN", """
        <img src="/photo.jpg"><button>  <svg><path/></svg></button>
        <a href="/link"><img alt=""></a><svg role="img"><defs><title>Hidden</title></defs></svg>
        """, 4)
        self.assert_check(15, "PASS", """
        <img src="/photo.jpg" alt=""><button><span>Open</span></button>
        <button aria-label="Search"><svg><path/></svg></button>
        <a href="/link" aria-labelledby="label"></a><a href="/" title="Home"></a>
        <svg role="img"><title>Map</title><path/></svg><svg role="img" aria-label="Chart"/>
        """, 0)

    def test_c16_document_title_and_language(self):
        self.assert_check(16, "PASS", page(), 0)
        self.assert_check(16, "PASS", "<title>Fragment</title><p>Some text</p>", 0)
        self.assert_check(16, "INFO", "<html><title> </title>", 2)
        self.assert_check(16, "INFO", "<svg><title>Map</title></svg>", 1)


class AuditCommand(unittest.TestCase):
    def cli(self, source, *args, error=None):
        stdout, stderr = StringIO(), StringIO()
        with patch.object(audit.Path, "read_text", return_value=source, side_effect=error):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = audit.main(["fixture.html", *args])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_email_skips_theme_and_motion_and_caps_colors(self):
        css = ":root{--ink:#000}.a{animation:fade 1s}@keyframes fade{to{opacity:1}}" + "p{color:#fff}" * 11
        code, stdout, stderr = self.cli(page(css), "--profile", "email", "--json")
        self.assertEqual((code, stderr), (0, ""))
        email = json.loads(stdout)
        self.assertEqual(email["profile"], "email")
        by_id = {item["id"]: item for item in email["checks"]}
        self.assertEqual(by_id["C01"]["level"], "WARN")
        for identifier in ("C03", "C04", "C10"):
            self.assertEqual(by_id[identifier]["level"], "SKIP")
            self.assertEqual(by_id[identifier]["summary"], "skipped for the email profile")
        _, stdout, _ = self.cli(page(css), "--json", "--max-raw-colors", "10")
        by_id = {item["id"]: item for item in json.loads(stdout)["checks"]}
        self.assertEqual([by_id[id]["level"] for id in ("C01", "C03", "C10")], ["FAIL", "WARN", "FAIL"])

    def test_json_order_shape_and_exit_codes(self):
        code, stdout, stderr = self.cli(page(content="<p>A &mdash; B</p>"), "--json", "--no-em-dashes")
        self.assertEqual((code, stderr), (1, ""))
        report = json.loads(stdout)
        self.assertEqual(set(report), {"file", "profile", "summary", "checks"})
        self.assertEqual(report["summary"], {"FAIL": 1, "WARN": 0, "PASS": 12, "INFO": 2, "SKIP": 1})
        self.assertEqual(report["file"], "fixture.html")
        self.assertEqual(report["profile"], "page")
        self.assertEqual([item["id"] for item in report["checks"]], [f"C{i:02}" for i in range(1, 17)])
        for item in report["checks"]:
            self.assertEqual(set(item), {"id", "title", "level", "summary", "count", "examples"})

        code, stdout, stderr = self.cli(page(), error=FileNotFoundError(2, "No such file"))
        self.assertEqual((code, stdout), (2, ""))
        self.assertEqual(stderr.splitlines(), ["page-checker: cannot read fixture.html: No such file"])
        self.assertEqual(self.cli(page())[0], 0)

    def test_text_report_order_and_example_limit(self):
        source = stylesheet("p{color:#fff}") + "\n" + "\n".join("<p>TODO</p>" for _ in range(7))
        code, output, stderr = self.cli(source)
        self.assertEqual((code, stderr), (1, ""))
        lines = output.splitlines()
        self.assertEqual(lines[0], "PAGE CHECK fixture.html: 1 FAIL, 2 WARN, 8 PASS, 3 INFO, 2 SKIP")
        self.assertTrue(lines[1].startswith("FAIL C09 Placeholder content:"))
        self.assertEqual(lines[2:7], [f"  line {line}: TODO" for line in range(2, 7)])
        self.assertEqual(lines[7], "  ... and 2 more")
        self.assertTrue(lines[8].startswith("WARN C01 Raw colors outside tokens:"))
        self.assertEqual(lines[-2], "SKIP: C07, C08")
        self.assertTrue(lines[-1].startswith("PASS: C02, C04, C05, "))

    def test_style_rules_are_off_unless_asked_for(self):
        source = page("p{color:#fff}" * 11, '<p class="icon-sparkle">Acme &mdash; example.com</p>')
        code, stdout, stderr = self.cli(source, "--json")
        self.assertEqual((code, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["summary"]["FAIL"], 0)
        for options, identifier in ((["--no-em-dashes"], "C07"), (["--no-sparkles"], "C08"),
                                    (["--max-raw-colors", "10"], "C01"),
                                    (["--strict-placeholders"], "C09")):
            with self.subTest(options=options):
                code, stdout, _ = self.cli(source, "--json", *options)
                self.assertEqual(code, 1)
                self.assertEqual([item["id"] for item in json.loads(stdout)["checks"]
                                  if item["level"] == "FAIL"], [identifier])

    def test_raw_color_limit_must_be_a_whole_number_of_zero_or_more(self):
        for value in ("-1", "ten"):
            with self.subTest(value=value), redirect_stderr(StringIO()) as stderr:
                with self.assertRaises(SystemExit) as stopped:
                    audit.main(["fixture.html", f"--max-raw-colors={value}"])
                self.assertEqual(stopped.exception.code, 2)
                self.assertIn("--max-raw-colors", stderr.getvalue())

    def test_malformed_html_and_css_continue(self):
        malformed = "<![unknown]><div><p>A &mdash; B<style>\n.card { color: #fff;"
        code, output, stderr = self.cli(malformed, "--json", "--no-em-dashes")
        self.assertEqual((code, stderr), (1, ""))
        report = json.loads(output)
        self.assertEqual(report["checks"][0]["examples"], [{"line": 2, "snippet": "color: #fff"}])
        self.assertEqual(report["checks"][6]["level"], "FAIL")

    def test_snippets_are_bounded_and_source_lines_survive_css_comments(self):
        css = "<style>\n/* #fff\n   &mdash; */\np {\n color: #123456;\n}\n</style>"
        self.assertEqual(check(1, css)["examples"], [{"line": 5, "snippet": "color: #123456"}])
        url = '<img alt="" src="https://long.test/' + "a" * 110 + '?secret=1">'
        self.assertEqual(len(check(14, url)["examples"][0]["snippet"]), 100)
        self.assertNotIn("secret", check(14, url)["examples"][0]["snippet"])


if __name__ == "__main__":
    unittest.main()
