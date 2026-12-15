# SPDX-License-Identifier: Apache-2.0
"""The viewer header does not carry site breadcrumb links."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"


def test_the_header_has_no_site_breadcrumb():
    pages = [
        (ROOT / "viewer" / "index.html").read_text(encoding="utf-8"),
        (STATIC / "index.html").read_text(encoding="utf-8"),
    ]
    for page in pages:
        header, _, rest = page.partition("</header>")
        assert rest
        assert 'class="site-nav"' not in header
        assert "https://docs.livingprooflabs.com/" not in header
