# SPDX-License-Identifier: Apache-2.0
"""The print stylesheet keeps verdict marks readable and drops the run filter on paper."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "viewer" / "style.css"
SHIPPED = ROOT / "src" / "livingproof_reporter" / "static" / "style.css"


def _print_blocks(css: str) -> str:
    blocks = []
    for match in re.finditer(r"@media print\s*\{", css):
        depth, at = 1, match.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[at], 0)
            at += 1
        blocks.append(css[match.end() : at - 1])
    assert blocks
    return "\n".join(blocks)


def _compact(css: str) -> str:
    return re.sub(r"\s+", "", css)


def test_verdict_marks_keep_their_fill_when_printed():
    for path in (SOURCE, SHIPPED):
        block = _compact(_print_blocks(path.read_text(encoding="utf-8")))
        assert ".eval-pip,.history-mark{" in block, path
        assert "print-color-adjust:exact" in block, path


def test_the_run_filter_is_hidden_on_paper_but_the_count_is_not():
    for path in (SOURCE, SHIPPED):
        block = _compact(_print_blocks(path.read_text(encoding="utf-8")))
        assert ".history-findlabel,.history-findinput{display:none" in block, path
        assert ".history-count" not in block, path
