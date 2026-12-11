# SPDX-License-Identifier: Apache-2.0
"""Stored hashes, digests, commits, and run ids use a monospace face."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"

MONO = """.stored-id {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.95em;
  overflow-wrap: anywhere;
}"""

STORED_LABELS = ("Run ID", "Config Digest", "Commit", "Digest")
OTHER_LABELS = ("Verifier Version", "CI Run", "Trial", "Format", "Started At", "File")


def _between(text: str, start: str, end: str) -> str:
    begin = text.index(start)
    finish = text.index(end, begin + len(start))
    return text[begin:finish]


def test_stored_identifiers_use_a_monospace_face():
    styles = [
        (ROOT / "viewer" / "style.css").read_text(encoding="utf-8"),
        (STATIC / "style.css").read_text(encoding="utf-8"),
    ]
    sources = [
        (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8"),
        (STATIC / "app.js").read_text(encoding="utf-8"),
    ]
    for css in styles:
        assert MONO in css
        rule = css[css.index(".stored-id {") : css.index("}", css.index(".stored-id {"))]
        assert "url(" not in rule
        assert "https://" not in rule
    for text in sources:
        assert 'className = "stored-id"' in text
        labels = _between(text, "STORED_ID_LABELS", ");")
        for label in STORED_LABELS:
            assert f'"{label}"' in labels
        for label in OTHER_LABELS:
            assert f'"{label}"' not in labels
        face = _between(text, "function storedId", "function displayValue")
        assert 'className = "stored-id"' in face
        assert "textContent = value" in face
        shown = _between(text, "function displayValue", "function appendStoredId")
        assert "STORED_ID_LABELS.has(label)" in shown
        assert "storedId(value)" in shown
        assert 'value !== ""' in shown
        button = _between(text, "function runButtonLabel", "function loadSchema")
        assert "appendStoredId(label, trial || id)" in button
        assert "appendStoredId(label, id)" in button
        trials = _between(text, "function trialsTable", "function renderTrialsBlock")
        assert 'column.key === "digest"' in trials
        assert "storedId(value)" in trials
        evidence = _between(text, "function renderEvidence", "function renderStoredReport")
        assert 'displayValue("Digest", row.digest)' in evidence
        detail = _between(text, "function renderRunDetail", "function loadRun")
        assert 'displayValue("Run ID", run.id)' in detail
        assert "displayValue(row.label, row.value)" in detail
        assert "innerHTML" not in detail
