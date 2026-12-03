"""Regression checks for the 2026-12-03 UI fixes.

Run: python -m pytest tests/ -q   (or: python tests/test_ui_regressions.py)

Static checks run anywhere. The layout checks open the real pages in a
headless browser and are skipped when Playwright is not installed.
"""
import functools
import http.server
import re
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "style.css").read_text(encoding="utf-8")


def _lum(hex_):
    c = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a, b):
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def dark_tokens():
    block = re.search(r'\[data-theme="dark"\]\s*\{(.*?)\}', CSS, re.S).group(1)
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{6})", block))


class StaticChecks(unittest.TestCase):
    def test_dark_oxide_meets_aa_on_every_dark_surface(self):
        t = dark_tokens()
        for bg in ("bg-canvas", "bg-surface", "bg-card", "bg-card-alt"):
            with self.subTest(bg=bg):
                self.assertGreaterEqual(contrast(t["color-oxide"], t[bg]), 4.5)

    def test_dark_oxide_hover_fills_use_dark_text(self):
        for sel in (".cta-btn:hover", ".detective-send-btn:hover", ".btn-gh:hover"):
            self.assertIn('[data-theme="dark"] ' + sel, CSS)
        t = dark_tokens()
        self.assertGreaterEqual(contrast(t["bg-canvas"], t["color-oxide"]), 4.5)

    def test_inputs_have_labels(self):
        for page, input_id in (("index.html", "pkmnChatInputFront"), ("projects.html", "projectSearch")):
            html = (ROOT / page).read_text(encoding="utf-8")
            with self.subTest(page=page):
                self.assertRegex(html, r'<label[^>]*\bfor="%s"' % input_id)

    def test_mobile_masthead_scales_with_viewport(self):
        mobile = CSS[CSS.index("@media (max-width: 768px)"):]
        self.assertRegex(mobile, r"\.masthead-title\s*\{[^}]*font-size:\s*min\([^)]*vw\)")


try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright not installed")
class LayoutChecks(unittest.TestCase):
    """No sideways overflow and no clipped text at phone widths, both themes."""

    @classmethod
    def setUpClass(cls):
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
        handler.log_message = lambda *a: None
        cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = "http://127.0.0.1:%d/" % cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def test_no_overflow_at_phone_widths(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                for width in (390, 320):
                    for theme in ("light", "dark"):
                        ctx = browser.new_context(viewport={"width": width, "height": 844})
                        ctx.add_init_script("localStorage.setItem('zer0-theme', '%s')" % theme)
                        page = ctx.new_page()
                        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(self.base) else r.abort())
                        for path in ("index.html", "projects.html"):
                            page.goto(self.base + path, wait_until="load")
                            page.wait_for_timeout(500)
                            wide = page.evaluate(
                                """(vw) => [...document.querySelectorAll('body *')]
                                    .filter(e => { const s = getComputedStyle(e); const r = e.getBoundingClientRect();
                                      return r.width && r.right > vw + 1 && s.position !== 'fixed' && s.position !== 'absolute'; })
                                    .map(e => e.tagName + '.' + e.className).slice(0, 5)""", width)
                            with self.subTest(width=width, theme=theme, page=path):
                                self.assertEqual(wide, [])
                        ctx.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
