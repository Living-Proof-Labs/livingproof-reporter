# SPDX-License-Identifier: Apache-2.0
"""The viewer header carries the earlier report's site breadcrumb."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"

LINKS = (
    ("https://docs.livingprooflabs.com/", "Documentation home"),
    ("https://docs.livingprooflabs.com/livingproof-reporter/overview.html", "Overview"),
    ("https://docs.livingprooflabs.com/livingproof-reporter/index.html", "Reports"),
)


def test_the_header_has_the_earlier_report_breadcrumb():
    pages = [
        (ROOT / "viewer" / "index.html").read_text(encoding="utf-8"),
        (STATIC / "index.html").read_text(encoding="utf-8"),
    ]
    styles = [
        (ROOT / "viewer" / "style.css").read_text(encoding="utf-8"),
        (STATIC / "style.css").read_text(encoding="utf-8"),
    ]
    for page in pages:
        header, _, rest = page.partition("</header>")
        assert rest
        assert '<nav class="site-nav" aria-label="Site">' in header
        assert header.index('class="site-nav"') < header.index('class="eyebrow"')
        previous = -1
        for href, label in LINKS:
            anchor = f'<a href="{href}">{label}</a>'
            assert anchor in header
            previous = header.index(anchor, previous + 1)
        assert header.count('<span class="site-nav-sep" aria-hidden="true">/</span>') == 2
        assert "verification-reports-action" not in header
    for css in styles:
        assert ".site-nav {" in css
        assert ".site-nav a {" in css
        assert ".site-nav a:hover {" in css
        assert ".site-nav-sep {" in css
        assert "color: #2aa8a0;" in css
        assert "color: #64dfc7;" in css
        assert "color: #f8fafc;" in css
        assert "margin-inline: 0.4rem;" in css
