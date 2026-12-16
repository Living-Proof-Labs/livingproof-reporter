# SPDX-License-Identifier: Apache-2.0
"""The header offers the earlier report's System, Light, and Dark control."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"

LIGHT = """html:has(#theme-light:checked) {
  color-scheme: light;
  --bg: #f4f7fb;
  --bg-muted: #e8eef5;
  --surface: #ffffff;
  --border: #d5dee9;
  --text: #1f2328;
  --muted: #59636e;
  --shadow: 0 12px 32px rgba(1, 21, 45, 0.06);
  --pass: #1a7f37;
  --fail: #cf222e;
  --inconclusive: #9a6700;
  --link: #0b6e6c;
  --link-hover: #08524f;
  --pip-ink: #fff;
}"""

DARK = """html:has(#theme-dark:checked) {
  color-scheme: dark;
  --bg: #0d1117;
  --bg-muted: #111827;
  --surface: #161b22;
  --border: #30363d;
  --text: #e6edf3;
  --muted: #8b949e;
  --shadow: 0 16px 40px rgba(0, 0, 0, 0.35);
  --pass: #3fb950;
  --fail: #f85149;
  --inconclusive: #d29922;
  --link: #64dfc7;
  --link-hover: #8ef3e4;
  --pip-ink: #1a1200;
}"""


def test_the_header_has_the_earlier_colour_theme_control():
    pages = [
        (ROOT / "viewer" / "index.html").read_text(encoding="utf-8"),
        (STATIC / "index.html").read_text(encoding="utf-8"),
    ]
    source_css = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    built_css = (STATIC / "style.css").read_text(encoding="utf-8")
    for page in pages:
        header, _, rest = page.partition("</header>")
        assert rest
        assert '<fieldset class="theme">' in header
        assert "<legend>Colour theme</legend>" in header
        assert 'id="theme-system" value="system" checked' in header
        assert 'id="theme-light" value="light"' in header
        assert 'id="theme-dark" value="dark"' in header
        assert "> System</label>" in header
        assert "> Light</label>" in header
        assert "> Dark</label>" in header
        assert header.index('<fieldset class="theme">') < header.index("<h1>")
    assert "@media (prefers-color-scheme: dark)" in source_css
    assert LIGHT in source_css
    assert DARK in source_css
    assert "border-radius: 999px;" in source_css
    assert "background: rgba(14, 135, 133, 0.35);" in source_css
    assert "color: var(--pip-ink);" in source_css
    assert 'font-family: "DM Sans"' in source_css
    assert "@media (prefers-color-scheme:dark)" in built_css
    assert "html:has(#theme-light:checked)" in built_css
    assert "html:has(#theme-dark:checked)" in built_css
    assert "--pip-ink" in built_css
    assert "font-family:DM Sans" in built_css
