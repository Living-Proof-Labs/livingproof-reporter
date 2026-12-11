# SPDX-License-Identifier: Apache-2.0
"""The history and compare pages render in a real browser from the assembled fixture."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from livingproof_reporter.server import create_server

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "rendered_probe.mjs"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
TWENTY = "unitree-g1-stock-mujoco-out-and-back-20"

pytestmark = pytest.mark.usefixtures("node")


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    message = "Chrome or Chromium is needed to render the viewer"
    if os.environ.get("CI") == "true":
        pytest.fail(message + " (the GitHub ubuntu runner ships Google Chrome)")
    pytest.skip(message)


@pytest.fixture(scope="module")
def rendered() -> dict:
    chrome = _chrome()
    server = create_server(HISTORY, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # The probe removes this folder itself; the finally below covers a probe
    # that was killed before it could.
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    try:
        payload = {
            "chrome": chrome,
            "profile": profile,
            "base": f"http://127.0.0.1:{server.server_address[1]}/",
            "trial": TWENTY,
            "filter": "out-and-back-20",
        }
        done = subprocess.run(
            ["node", str(PROBE)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
            timeout=90,
        )
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile, ignore_errors=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_history_page_renders_every_run_with_its_breadcrumb(rendered):
    history = rendered["history"]
    assert history["title"] == "Run history"
    assert history["crumbs"][-1] == {"text": "Run history", "href": None, "current": "page"}
    assert history["rows"] == 24
    assert history["count"] == "24 runs"
    assert len(history["names"]) == 3
    assert f"#compare={TWENTY}" in history["names"]


def test_find_a_run_narrows_the_rendered_list(rendered):
    filtered = rendered["filtered"]
    assert filtered["rows"] == 10
    assert filtered["count"] == "10 runs"
    assert filtered["trials"] == [TWENTY]


def test_compare_route_renders_the_compare_view(rendered):
    compare = rendered["compare"]
    assert compare["title"] == "Compare runs"
    texts = [crumb["text"] for crumb in compare["crumbs"]]
    assert texts[-2:] == ["Run history", "Compare"]
    assert compare["crumbs"][-2]["href"] == "#history"
    assert compare["crumbs"][-1]["current"] == "page"
    assert compare["name"] == TWENTY
    assert compare["rows"] == 10
    assert compare["failedRows"] == 6
    assert compare["passRate"] == "40%"
    assert compare["runSort"] == "descending"


def test_scroll_region_is_named_and_marks_sit_under_their_headings(rendered):
    compare = rendered["compare"]
    assert compare["regionRole"] == "region"
    assert compare["regionFocusable"]
    assert compare["regionLabel"]
    assert compare["viewport"] == 1280
    assert compare["markOffset"] < 2


def test_headings_sort_the_rendered_table(rendered):
    sorted_view = rendered["sorted"]
    assert sorted_view["findingsSort"] == "descending"
    assert sorted_view["runSort"] is None
    counts = [int(cell) for cell in sorted_view["findings"]]
    assert counts == sorted(counts, reverse=True)


def test_breadcrumb_route_returns_to_history(rendered):
    assert rendered["back"] == {"title": "Run history", "rows": 24}
