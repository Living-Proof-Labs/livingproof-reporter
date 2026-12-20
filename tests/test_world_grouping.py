# SPDX-License-Identifier: Apache-2.0
"""World-based grouping for the Scenarios list (issue #188): interactive Run
history and printable static index."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
PROBE = Path(__file__).with_name("world_grouping_probe.mjs")
PRERENDER = ROOT / "tools" / "printable" / "prerender.mjs"
CDP = ROOT / "tools" / "printable" / "cdp.mjs"

pytestmark = pytest.mark.usefixtures("node")


def _probe(
    index: dict,
    runs: dict,
    *,
    world_titles: dict | None = None,
    humanize: list[str] | None = None,
) -> dict:
    payload = {
        "index": index,
        "runs": runs,
        "worldTitles": world_titles or {},
        "humanize": humanize or [],
    }
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _uuid7(seq: int) -> str:
    """Deterministic ascending UUIDv7 ids for tests."""
    return f"019c0000-{seq:04x}-7000-8000-000000000001"


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    if os.environ.get("CI") == "true":
        pytest.fail("Chrome or Chromium is needed for live world-grouping tests")
    pytest.skip("Chrome or Chromium not found")


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_world_report(results_dir: Path) -> None:
    """Build a multi-world results folder with 7 scenarios across 3 groups."""
    specs = [
        (
            "alpha-corner-1",
            "FAIL",
            "2026-12-19T10:00:00Z",
            "hallway-corner",
            "Corner hallway",
            None,
        ),
        (
            "alpha-corner-2",
            "FAIL",
            "2026-12-19T11:00:00Z",
            "hallway-corner",
            "Corner hallway",
            None,
        ),
        (
            "alpha-corner-3",
            "PASS",
            "2026-12-19T12:00:00Z",
            "hallway-corner",
            "Corner hallway",
            None,
        ),
        ("alpha-corner-3", "FAIL", "2026-12-19T08:00:00Z", "stairwell-north", None, None),
        ("beta-stairs-1", "PASS", "2026-12-19T13:00:00Z", "stairwell-north", None, None),
        ("beta-stairs-2", "INCONCLUSIVE", "2026-12-19T14:00:00Z", "stairwell-north", None, None),
        ("beta-stairs-3", "FAIL", "2026-12-19T15:00:00Z", "stairwell-north", None, None),
        ("gamma-mock", "PASS", "2026-12-19T16:00:00Z", None, None, None),
    ]
    specs.sort(key=lambda item: item[2])

    index_runs = []
    for seq, (trial, verdict, started_at, world_id, world_doc_title, index_world) in enumerate(
        specs, start=1
    ):
        run_id = _uuid7(seq)
        run_dir = results_dir / "runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        artifacts = []
        if world_id is not None and world_doc_title is not None:
            world_path = run_dir / "world" / "world.json"
            world_path.parent.mkdir(parents=True, exist_ok=True)
            raw = json.dumps({"id": world_id, "title": world_doc_title}).encode("utf-8")
            world_path.write_bytes(raw)
            artifacts.append(
                {
                    "path": "world/world.json",
                    "role": "x-world",
                    "media_type": "application/json",
                    "sha256": _sha(raw),
                    "size_bytes": len(raw),
                    "title": "World document",
                    "description": "Stored world definition",
                    "producer": "verifier",
                }
            )
        run_doc: dict = {
            "format": "livingproof-run-result/2.0.0",
            "id": run_id,
            "verdict": verdict,
            "started_at": started_at,
            "trial": {"name": trial},
            "evaluators": [],
            "artifacts": artifacts,
            "provenance": {"completed_at": started_at},
        }
        if world_id is not None:
            run_doc["world"] = {
                "id": world_id,
                "version": "1.0.0",
                "sha256": _sha(world_id.encode("utf-8")),
            }
        (run_dir / "run.json").write_text(json.dumps(run_doc, indent=2), encoding="utf-8")

        entry: dict = {
            "id": run_id,
            "verdict": verdict,
            "started_at": started_at,
            "trial": {"name": trial},
            "manifest": f"runs/{run_id}/run.json",
        }
        if index_world is not None:
            entry["world"] = index_world
        index_runs.append(entry)

    index_doc = {"runs": index_runs}
    (results_dir / "index.json").write_text(json.dumps(index_doc, indent=2), encoding="utf-8")


def test_world_grouping_prefers_index_world_over_run_json_and_resolves_titles():
    entries = [
        {
            "id": _uuid7(i),
            "trial": {"name": f"scenario-{i}"},
            "verdict": "PASS" if i % 2 == 0 else "FAIL",
            "started_at": f"2026-12-19T{10 + i:02d}:00:00Z",
            **({"world": {"id": "index-world", "title": "Index World Title"}} if i == 1 else {}),
        }
        for i in range(1, 7)
    ]
    runs = {
        _uuid7(1): {"world": {"id": "run-world", "title": "Run World Title"}},
        _uuid7(2): {"world": {"id": "hallway-corner"}},
        _uuid7(3): {"world": {"id": "hallway-corner"}},
        _uuid7(4): {"world": {"id": "hallway-open"}},
        _uuid7(5): {"world": {"id": "hallway-open"}},
        _uuid7(6): {},
    }
    out = _probe(
        {"runs": entries},
        runs,
        world_titles={"hallway-corner": "Corner hallway"},
        humanize=["hallway-corner", "hallway-open", "stairs_up"],
    )
    assert out["shouldGroup"] is True
    assert out["humanized"] == ["Hallway corner", "Hallway open", "Stairs up"]
    run1 = next(r for r in out["runs"] if r["id"] == _uuid7(1))
    assert run1["worldId"] == "index-world"
    assert run1["worldTitle"] == "Index World Title"
    assert [(g["worldId"], g["title"]) for g in out["groups"]] == [
        ("hallway-corner", "Corner hallway"),
        ("hallway-open", "Hallway open"),
        ("index-world", "Index World Title"),
        (None, "No world recorded"),
    ]


def test_cross_world_scenario_uses_latest_run_world_without_duplicating():
    entries = [
        {
            "id": _uuid7(1),
            "trial": {"name": "s-migrated"},
            "verdict": "FAIL",
            "started_at": "2026-12-19T10:00:00Z",
        },
        {
            "id": _uuid7(2),
            "trial": {"name": "s-migrated"},
            "verdict": "PASS",
            "started_at": "2026-12-19T11:00:00Z",
        },
        {
            "id": _uuid7(3),
            "trial": {"name": "s-a"},
            "verdict": "PASS",
            "started_at": "2026-12-19T12:00:00Z",
        },
        {
            "id": _uuid7(4),
            "trial": {"name": "s-b"},
            "verdict": "FAIL",
            "started_at": "2026-12-19T13:00:00Z",
        },
        {
            "id": _uuid7(5),
            "trial": {"name": "s-c"},
            "verdict": "PASS",
            "started_at": "2026-12-19T14:00:00Z",
        },
        {
            "id": _uuid7(6),
            "trial": {"name": "s-d"},
            "verdict": "PASS",
            "started_at": "2026-12-19T15:00:00Z",
        },
        {
            "id": _uuid7(7),
            "trial": {"name": "s-e"},
            "verdict": "FAIL",
            "started_at": "2026-12-19T16:00:00Z",
        },
    ]
    runs = {
        _uuid7(1): {"world": {"id": "world-old"}},
        _uuid7(2): {"world": {"id": "world-new"}},
        _uuid7(3): {"world": {"id": "world-old"}},
        _uuid7(4): {"world": {"id": "world-old"}},
        _uuid7(5): {"world": {"id": "world-new"}},
        _uuid7(6): {"world": {"id": "world-new"}},
        _uuid7(7): {"world": {"id": "world-new"}},
    }
    out = _probe({"runs": entries}, runs)
    assert out["shouldGroup"] is True
    by_world = {g["worldId"]: [s["name"] for s in g["scenarios"]] for g in out["groups"]}
    assert "s-migrated" in by_world["world-new"]
    assert "s-migrated" not in by_world["world-old"]
    all_names = [s["name"] for g in out["groups"] for s in g["scenarios"]]
    assert len(all_names) == len(set(all_names)) == 6


def test_rollup_includes_non_pass_fail_verdicts_and_sums_to_scenario_count():
    verdicts = ["PASS", "FAIL", "INCONCLUSIVE", "UNSUPPORTED", "PASS", "FAIL"]
    entries = [
        {
            "id": _uuid7(i),
            "trial": {"name": f"scen-{i}"},
            "verdict": v,
            "started_at": f"2026-12-19T{10 + i:02d}:00:00Z",
        }
        for i, v in enumerate(verdicts, start=1)
    ]
    runs = {_uuid7(i): {"world": {"id": "world-a" if i <= 4 else "world-b"}} for i in range(1, 7)}
    out = _probe({"runs": entries}, runs)
    world_a = next(g for g in out["groups"] if g["worldId"] == "world-a")
    assert world_a["rollup"] == [
        {"verdict": "PASS", "label": "passed", "count": 1},
        {"verdict": "FAIL", "label": "failed", "count": 1},
        {"verdict": "INCONCLUSIVE", "label": "inconclusive", "count": 1},
        {"verdict": "UNSUPPORTED", "label": "unsupported", "count": 1},
    ]
    assert sum(item["count"] for item in world_a["rollup"]) == len(world_a["scenarios"])
    world_b = next(g for g in out["groups"] if g["worldId"] == "world-b")
    assert world_b["rollup"] == [
        {"verdict": "PASS", "label": "passed", "count": 1},
        {"verdict": "FAIL", "label": "failed", "count": 1},
    ]


def test_flat_list_fallbacks_for_small_single_world_or_unrecorded_reports():
    entries6 = [
        {
            "id": _uuid7(i),
            "trial": {"name": f"s-{i}"},
            "verdict": "PASS",
            "started_at": f"2026-12-19T{10 + i:02d}:00:00Z",
        }
        for i in range(1, 7)
    ]
    assert _probe({"runs": entries6}, {})["shouldGroup"] is False
    single_world = {_uuid7(i): {"world": {"id": "only-world"}} for i in range(1, 7)}
    assert _probe({"runs": entries6}, single_world)["shouldGroup"] is False
    entries5 = entries6[:5]
    two_worlds5 = {_uuid7(i): {"world": {"id": "w-a" if i <= 3 else "w-b"}} for i in range(1, 6)}
    assert _probe({"runs": entries5}, two_worlds5)["shouldGroup"] is False
    two_worlds6 = {_uuid7(i): {"world": {"id": "w-a" if i <= 3 else "w-b"}} for i in range(1, 7)}
    assert _probe({"runs": entries6}, two_worlds6)["shouldGroup"] is True


def test_interactive_world_grouping_controls_session_storage_and_printable_index(tmp_path):
    chrome = _chrome()
    results = tmp_path / "results"
    report = tmp_path / "report"
    _write_world_report(results)
    assemble(results, report)

    done = subprocess.run(
        ["node", str(PRERENDER), "--chrome", chrome, "--report", str(report)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    print_html = (report / "print" / "index.html").read_text(encoding="utf-8")
    assert "Runs by world and scenario" in print_html
    assert "Corner hallway" in print_html
    assert "Stairwell north" in print_html
    assert "No world recorded" in print_html
    assert "1 inconclusive" in print_html
    assert "<script" not in print_html
    assert (
        print_html.index("Corner hallway")
        < print_html.index("Stairwell north")
        < print_html.index("No world recorded")
    )
    run_links = re.findall(r'<a href="[^"]+/">(Run on [^<]+)</a>', print_html)
    assert len(run_links) == 8
    assert all(
        re.fullmatch(r"Run on \d{1,2} [A-Z][a-z]{2}, \d{2}:\d{2}", label) for label in run_links
    ), run_links

    handler = functools.partial(_Quiet, directory=str(report))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_address[1]}/"
        script = (
            "import { openChrome } from " + json.dumps(CDP.as_uri()) + ";\n"
            "const chrome = await openChrome(" + json.dumps(chrome) + ", { timeoutMs: 60000 });\n"
            "try {\n"
            "  await chrome.goto(" + json.dumps(base_url + "index.html") + ");\n"
            "  await chrome.waitFor(\"document.documentElement.dataset.historyReady === 'true'\", 15000);\n"
            "  const initial = await chrome.evaluate(\"(() => { const g = [...document.querySelectorAll('details.world-group')]; return { titles: g.map((x) => x.querySelector('.world-title')?.textContent?.trim()), open: g.map((x) => x.open), rollups: g.map((x) => x.querySelector('.world-rollup-counts')?.textContent?.trim()), span: document.querySelector('.history-span')?.textContent?.trim(), controls: [...document.querySelectorAll('.world-control-btn')].map((b) => b.textContent?.trim()) }; })()\");\n"
            "  await chrome.evaluate(\"document.querySelectorAll('.world-control-btn')[0].click()\");\n"
            "  const afterExpand = await chrome.evaluate(\"[...document.querySelectorAll('details.world-group')].map((x) => x.open)\");\n"
            "  await chrome.evaluate(\"document.querySelectorAll('.world-control-btn')[1].click()\");\n"
            "  const afterCollapse = await chrome.evaluate(\"[...document.querySelectorAll('details.world-group')].map((x) => x.open)\");\n"
            "  await chrome.evaluate(\"document.querySelector('details.world-group > summary').click()\");\n"
            "  await chrome.evaluate(\"window.location.hash = '#run=019c0000-0001-7000-8000-000000000001'\");\n"
            "  await chrome.waitFor(\"document.documentElement.dataset.runReady === '019c0000-0001-7000-8000-000000000001'\", 15000);\n"
            "  await chrome.evaluate(\"window.location.hash = '#history'\");\n"
            "  await chrome.waitFor(\"document.documentElement.dataset.historyReady === 'true'\", 15000);\n"
            "  const afterReturn = await chrome.evaluate(\"[...document.querySelectorAll('details.world-group')].map((x) => x.open)\");\n"
            "  process.stdout.write(JSON.stringify({ initial, afterExpand, afterCollapse, afterReturn }));\n"
            "} finally { await chrome.close(); }\n"
        )
        run_chrome = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            check=False,
        )
        assert run_chrome.returncode == 0, run_chrome.stderr
        result = json.loads(run_chrome.stdout)
        assert result["initial"]["titles"] == [
            "Corner hallway",
            "Stairwell north",
            "No world recorded",
        ]
        assert result["initial"]["open"] == [False, False, False]
        assert result["initial"]["controls"] == ["Expand all", "Collapse all"]
        assert "1 inconclusive" in result["initial"]["rollups"][1]
        assert "7 scenarios in 3 worlds" in result["initial"]["span"]
        assert result["afterExpand"] == [True, True, True]
        assert result["afterCollapse"] == [False, False, False]
        assert result["afterReturn"] == [True, False, False]
    finally:
        server.shutdown()
        server.server_close()
