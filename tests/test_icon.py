# SPDX-License-Identifier: Apache-2.0
"""A stored evaluator icon is painted as a mask, never as live SVG."""

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "icon_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
G1_RESULT = (
    ROOT
    / "fixtures"
    / "design"
    / "g1-hallway"
    / "runs"
    / "01a25f2c-0fd3-7286-9922-c10e236e02be"
    / "evaluators"
    / "example-clearance-check"
    / "result.json"
)

# The picture Rivet loaded: a style rule for the whole page, and a paint
# server on another host.
HOSTILE_ICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
    "<style>h2,h3{color:#f0f !important;font-size:3rem !important} "
    ".card{background:#fcc !important}</style>"
    '<circle cx="12" cy="12" r="8" style="fill:url(http://evil.invalid/p.svg#a)"/>'
    "</svg>"
)

pytestmark = pytest.mark.usefixtures("node")


def _icon(markup: str | None) -> str | None:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps({"icon": markup}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_a_hostile_icon_is_not_painted_and_cannot_request_another_host():
    painted = _icon(HOSTILE_ICON)
    assert painted is None
    rendered = json.dumps(painted)
    assert "evil.invalid" not in rendered
    assert "<style" not in rendered
    assert "style=" not in rendered

    style_only = _icon(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        "<style>h2{color:#f0f !important}</style>"
        '<circle cx="12" cy="12" r="8"/>'
        "</svg>"
    )
    assert style_only is None

    external_paint = _icon(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<circle cx="12" cy="12" r="8" fill="url(http://evil.invalid/p.svg#a)"/>'
        "</svg>"
    )
    assert external_paint is None
    assert "evil.invalid" not in json.dumps(external_paint)

    encoded = _icon(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        '<circle cx="12" cy="12" r="8" style="fill:url(%68ttp://evil.invalid/p.svg)"/>'
        "</svg>"
    )
    assert encoded is None

    app = (STATIC / "app.js").read_text(encoding="utf-8")
    page = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    style = (STATIC / "style.css").read_text(encoding="utf-8")
    source = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    assert "safeMarkIcon" in page
    assert "encodeURIComponent(safe)" in page
    assert "encodeURIComponent(card.iconSvg)" not in page
    assert "encodeURIComponent(markup)" not in page
    for text in (app, page):
        assert "importNode" not in text
        assert "DOMParser" not in text
        assert "innerHTML" not in text
    mask = (
        ".eval-glyph {\n"
        "  width: 1.2rem;\n"
        "  height: 1.2rem;\n"
        "  display: block;\n"
        "  background-color: currentColor;\n"
        "  mask-image: var(--mark-icon);\n"
        "  mask-repeat: no-repeat;\n"
        "  mask-position: center;\n"
        "  mask-size: contain;\n"
        "  mask-mode: alpha;\n"
        "}"
    )
    assert mask in source
    assert ".eval-glyph{" in style
    assert "mask-image:var(--mark-icon)" in style


def test_the_stored_example_icon_can_still_be_painted():
    stored = json.loads(G1_RESULT.read_text(encoding="utf-8"))["descriptor"]["icon"]
    painted = _icon(stored)
    assert painted == stored.strip()
    assert "<style" not in painted.lower()
    assert "evil.invalid" not in painted
    assert "currentColor" in painted
