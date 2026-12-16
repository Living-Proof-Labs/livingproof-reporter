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
    source_css = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    built_css = (STATIC / "style.css").read_text(encoding="utf-8")
    text = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    built = (STATIC / "app.js").read_text(encoding="utf-8")
    assert MONO in source_css
    rule = source_css[
        source_css.index(".stored-id {") : source_css.index("}", source_css.index(".stored-id {"))
    ]
    assert "url(" not in rule
    assert "https://" not in rule
    built_rule = built_css[
        built_css.index(".stored-id{") : built_css.index("}", built_css.index(".stored-id{"))
    ]
    assert "url(" not in built_rule
    assert "https://" not in built_rule
    assert "stored-id" in built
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
    # The legacy trials table keeps a digest only as a tooltip, never as text.
    trials = _between(text, "function trialsTable", "function renderTrialsBlock")
    assert 'column.key === "digest"' not in trials
    assert 'tr.title = "SHA-256 " + row.digest' in trials
    # Provenance is the one place a digest or id is text: eight characters,
    # in the monospace face, with the whole value behind a copy button.
    detail = _between(text, "function renderRunDetail", "function loadRun")
    assert 'shortIdNode(run.id, "run id")' in detail
    assert 'shortIdNode(row.value, "config digest")' in detail
    assert "displayValue(row.label, row.value)" in detail
    short = _between(text, "function shortIdNode", "function displayValue")
    assert 'className = "stored-id"' in short
    assert "shortHex(value, n)" in short
    assert "copyButton(value, what)" in short
    assert "innerHTML" not in detail
