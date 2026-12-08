# SPDX-License-Identifier: Apache-2.0
"""The README status stays truthful about what is released."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STALE_PHRASES = (
    "design only",
    "not yet approved to build",
    "Nothing described here is built",
)


def test_readme_omits_stale_status_phrases():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for phrase in STALE_PHRASES:
        assert phrase not in readme
    status = next(line for line in readme.splitlines() if line.startswith("Status:"))
    assert "static viewer" in status
    assert "serve" in status
    assert "livingproof report" in status
    assert "livingproof-reporter-viewer-<version>.tar.gz" in status
    assert "not published to PyPI" in status
