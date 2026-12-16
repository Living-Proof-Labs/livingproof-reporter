# SPDX-License-Identifier: Apache-2.0
"""The viewer header takes the earlier report masthead, title, and typeface."""

from pathlib import Path

from livingproof_reporter.viewer import VIEWER_FILES

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
FONT = "dm-sans-latin.woff2"


def test_the_header_uses_the_report_masthead_and_a_relative_typeface():
    pages = [
        (ROOT / "viewer" / "index.html").read_text(encoding="utf-8"),
        (STATIC / "index.html").read_text(encoding="utf-8"),
    ]
    source_css = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    built_css = (STATIC / "style.css").read_text(encoding="utf-8")
    license_text = (ROOT / "viewer" / "fonts" / "OFL.txt").read_text(encoding="utf-8").strip()
    for page in pages:
        assert '<link rel="stylesheet" href="style.css">' in page
        assert '<script src="run-files.js" defer></script>' in page
        assert '<script src="app.js" defer></script>' in page
        assert 'href="/' not in page
        assert 'src="/' not in page
        assert '<p class="eyebrow">Living Proof Labs</p>' in page
        assert "<h1>Living Proof Labs capability report</h1>" in page
        assert "<title>Living Proof Labs capability report</title>" in page
        assert (
            '<p class="subtitle">Fixture evidence, not robot safety certification. '
            "Stored decisions; no regrading. "
            "Incompatible environments and revisions remain separate.</p>"
        ) in page
        assert "Static viewer reading" not in page
        assert "Living Proof Verification" not in page
    assert license_text in built_css
    assert license_text in source_css
    assert 'font-family: "DM Sans"' in source_css
    assert 'url("dm-sans-latin.woff2")' in source_css
    assert ".report {" in source_css
    assert "gap: 1.35rem;" in source_css
    assert "border-radius: 1rem;" in source_css
    assert "0 12px 32px rgba(1, 21, 45, 0.06)" in source_css
    assert "font-family:DM Sans" in built_css
    assert "url(dm-sans-latin.woff2)" in built_css
    assert "url(/" not in built_css
    assert "https://fonts.googleapis.com" not in built_css
    assert "#01152d" in built_css
    assert "3px solid #0e8785" in built_css
    assert "#64dfc7" in built_css
    assert ".report{" in built_css
    assert "minmax(260px, 1fr) minmax(0, 2fr)" not in built_css
    for page in pages:
        assert '<main class="report">' in page
        assert 'class="card"' in page
        assert 'class="layout"' not in page
        assert 'class="panel"' not in page
        assert "Run Detail" not in page
    source = (ROOT / "viewer" / "fonts" / FONT).read_bytes()
    shipped = (STATIC / FONT).read_bytes()
    assert source[:4] == b"wOF2"
    assert shipped == source
    assert FONT in VIEWER_FILES
