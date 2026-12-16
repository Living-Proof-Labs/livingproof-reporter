# SPDX-License-Identifier: Apache-2.0
"""The page ends with the earlier report's reading-guide footer."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"

HREF = "https://docs.livingprooflabs.com/reading-reports.html"
LABEL = "How to read this report"
ANCHOR = f'<a href="{HREF}">{LABEL}</a>'

FOOT = """.foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.55rem 0.85rem;
  margin: 1rem 0 0;
  color: var(--muted);
  font-size: 0.85rem;
}"""


def test_the_page_has_the_reading_guide_footer():
    pages = [
        (ROOT / "viewer" / "index.html").read_text(encoding="utf-8"),
        (STATIC / "index.html").read_text(encoding="utf-8"),
    ]
    source_css = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    built_css = (STATIC / "style.css").read_text(encoding="utf-8")
    for page in pages:
        main, separator, after_main = page.partition("</main>")
        assert separator
        footer, scripts, _rest = after_main.partition("<script")
        assert scripts
        assert '<footer class="report-footer">' in footer
        assert f'<p class="foot">{ANCHOR}</p>' in footer
        assert footer.count(HREF) == 1
        assert ANCHOR not in main
        assert 'href="/' not in footer
        assert "verification-reports-action" not in footer
    assert ".page-header-inner,\n.report,\n.report-footer {" in source_css
    assert FOOT in source_css
    assert ".foot a {\n  text-decoration-thickness: 1px;" in source_css
    assert ".foot a:focus-visible {\n  outline: 3px solid var(--link);" in source_css
    assert source_css.count(".report-footer {") >= 2
    assert ".report-footer{" in built_css
    assert ".foot a" in built_css
