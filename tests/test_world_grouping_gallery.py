# SPDX-License-Identifier: Apache-2.0
"""The world-grouping design gallery fixture conforms and renders grouped."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from livingproof_results import assert_conforms, run_ids

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "design" / "world-grouping"
PRERENDER = ROOT / "tools" / "printable" / "prerender.mjs"
EXAMPLE_IDS = {"example-path-check", "example-timing-check", "example-clearance-check"}


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    if os.environ.get("CI") == "true":
        pytest.fail("Chrome or Chromium is needed for printable gallery tests")
    pytest.skip("Chrome or Chromium not found")


def test_world_grouping_gallery_fixture_conforms_and_uses_fictional_evaluators() -> None:
    assert_conforms(FIXTURE)
    ids = run_ids(FIXTURE)
    assert len(ids) == 13
    worlds_seen: set[str | None] = set()
    verdicts_seen: set[str] = set()
    trials_seen: set[str] = set()
    for run_id in ids:
        run_dir = FIXTURE / "runs" / run_id
        assert_conforms(run_dir)
        run_doc = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        assert run_doc["evaluators"], f"{run_id} has no evaluators"
        for ev in run_doc["evaluators"]:
            assert ev["id"] in EXAMPLE_IDS
        worlds_seen.add((run_doc.get("world") or {}).get("id"))
        verdicts_seen.add(run_doc["verdict"])
        trials_seen.add(run_doc["trial"]["name"])
    assert worlds_seen == {"hallway-corner", "hallway-open", None}
    assert {"PASS", "FAIL", "INCONCLUSIVE"}.issubset(verdicts_seen)
    assert len(trials_seen) == 7


@pytest.mark.usefixtures("node")
def test_world_grouping_gallery_prerenders_grouped_printable_index(tmp_path: Path) -> None:
    chrome = _chrome()
    report = tmp_path / "world-grouping"
    assemble(FIXTURE, report)
    done = subprocess.run(
        ["node", str(PRERENDER), "--chrome", chrome, "--report", str(report)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    html = (report / "print" / "index.html").read_text(encoding="utf-8")
    assert "Runs by world and scenario" in html
    assert "Corner hallway" in html
    assert "Open hallway" in html
    assert "No world recorded" in html
    assert "1 inconclusive" in html
    assert html.index("Corner hallway") < html.index("No world recorded")
    assert html.index("Open hallway") < html.index("No world recorded")
