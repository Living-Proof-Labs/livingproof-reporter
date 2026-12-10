# SPDX-License-Identifier: Apache-2.0
"""The full report shows the saved text of the open run's run.json."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"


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
        assert text.index('sectionCard("Files")') < text.rindex("renderStoredReport")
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
