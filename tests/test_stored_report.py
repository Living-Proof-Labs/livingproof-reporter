# SPDX-License-Identifier: Apache-2.0
"""The full report shows the saved text of the open run's run.json."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"

# A details element that is forced open on load. Native <details> stays closed
# unless the open attribute is set.
FORCED_OPEN = re.compile(
    r"""\.open\s*=\s*(?:true|!0)\b|setAttribute\(\s*['"]open['"]|<\s*details\b[^>]*\bopen\b"""
)


def test_the_shipped_page_shows_the_saved_run_text():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    source = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    style = (STATIC / "style.css").read_text(encoding="utf-8")
    css = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    for text in (app, source):
        assert "Full lossless report" in text
        assert "lossless-json" in text
        assert "response.text()" in text
        assert "JSON.parse" in text
        assert "JSON.stringify" not in text
        assert "01a25f2c-0fd3-7286-9922-c10e236e02be" not in text
        assert text.index('collapsedCard("Files", "files-card")') < text.rindex(
            "renderStoredReport"
        )
    wrap = (
        ".lossless-json {\n"
        "  margin: 0.75rem 0 0;\n"
        "  padding: 0.75rem 0.9rem;\n"
        "  max-width: 100%;\n"
        "  min-width: 0;\n"
        "  white-space: pre-wrap;\n"
        "  overflow-wrap: anywhere;\n"
    )
    for text in (style, css):
        assert ".lossless {" in text
        assert ".lossless-path" in text
        assert wrap in text
        assert "overflow-wrap: anywhere;" in text


def _between(text: str, start: str, end: str) -> str:
    begin = text.index(start)
    finish = text.index(end, begin + len(start))
    return text[begin:finish]


def test_the_full_lossless_report_starts_collapsed():
    sources = [
        (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8"),
        (STATIC / "app.js").read_text(encoding="utf-8"),
    ]
    styles = [
        (ROOT / "viewer" / "style.css").read_text(encoding="utf-8"),
        (STATIC / "style.css").read_text(encoding="utf-8"),
    ]
    for text in sources:
        body = _between(text, "function renderStoredReport", "function renderRunDetail")
        assert 'createElement("details")' in body
        assert 'className = "card lossless"' in body
        assert 'textContent = "Full lossless report"' in body
        assert 'className = "lossless-path"' in body
        assert 'textContent = "Saved as run.json"' in body
        assert "title = manifestPath" in body
        assert 'className = "lossless-json"' in body
        assert "textContent = stored" in body
        assert "keydown" not in body
        assert "addEventListener" not in body
        assert FORCED_OPEN.search(body) is None, body
    for css in styles:
        show = _between(css, ".lossless > summary::after {", ".lossless[open] > summary {")
        assert 'content: "Show"' in show
        hide = _between(css, ".lossless[open] > summary::after {", ".lossless-path {")
        assert 'content: "Hide"' in hide
