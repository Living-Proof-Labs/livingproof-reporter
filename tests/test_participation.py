# SPDX-License-Identifier: Apache-2.0
"""Stored participation, automated_verdict and predecessor_sha256 (results 4.8.0).

The viewer keeps reading stored verdicts and works out none of its own. An
evaluator entry stored as instructional, or with no stored verdict, or with
the stored verdict NONE, shows no verdict mark. An advisory entry keeps a
quiet "Advisory" label. A graded review revision shows its own stored verdict
as the headline and the stored original automated verdict beside it. The
predecessor digest shows only in Provenance. No evaluator is treated
differently by id. Every evaluator here is fictional.
"""

from __future__ import annotations

import functools
import hashlib
import json
import shutil
import subprocess
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from livingproof_results import check_conformance, rebuild_index, save_run

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "participation_probe.mjs"
RENDER = ROOT / "tests" / "participation_render_probe.mjs"
PRERENDER = ROOT / "tools" / "printable" / "prerender.sh"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
TWENTY = "unitree-g1-stock-mujoco-out-and-back-20"
PREDECESSOR_LABEL = "Predecessor Digest"

pytestmark = pytest.mark.usefixtures("node")


def _probe(payload: dict) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _entry(evaluator_id: str, **fields: str) -> dict:
    words = evaluator_id.replace("-", " ")
    return {"id": evaluator_id, "title": words[0].upper() + words[1:], "version": "1.0.0", **fields}


def test_cards_read_the_stored_participation_and_decide_the_mark():
    entries = [
        _entry("example-offer", participation="instructional"),
        _entry("example-review-a"),
        _entry("example-review-b", verdict="NONE"),
        _entry("example-review-c", verdict="PASS", participation="advisory"),
        _entry("example-review-d", participation="advisory"),
        _entry("example-review-d2", verdict="INCONCLUSIVE", participation="advisory"),
        _entry("example-review-e", verdict="FAIL", participation="grading"),
        _entry("example-legacy", verdict="INCONCLUSIVE"),
    ]
    cards = _probe({"cards": entries})["cards"]
    assert [c["participation"] for c in cards] == [
        "instructional",
        None,
        None,
        "advisory",
        "advisory",
        "advisory",
        "grading",
        None,
    ]
    assert [c["shows"] for c in cards] == [False, False, False, True, False, False, True, True]
    # A legacy entry keeps the verdict it stored, INCONCLUSIVE included.
    assert cards[-1]["verdict"] == "INCONCLUSIVE"


def test_only_contract_participation_values_are_read():
    got = _probe(
        {
            "entries": [
                {"participation": "advisory"},
                {"participation": "other"},
                {"participation": 3},
                {},
                None,
            ]
        }
    )["participations"]
    assert got == ["advisory", None, None, None, None]


def test_automated_verdict_is_shown_only_when_stored_and_different():
    runs = [
        {"verdict": "FAIL", "automated_verdict": "PASS"},
        {"verdict": "PASS", "automated_verdict": "PASS"},
        {"verdict": "PASS"},
        {"verdict": "PASS", "automated_verdict": "maybe"},
    ]
    got = _probe({"runs": runs})["runs"]
    assert [r["automated"] for r in got] == ["PASS", None, None, None]


def test_predecessor_digest_is_read_only_as_a_stored_sha256():
    digest = "a" * 64
    got = _probe({"runs": [{"predecessor_sha256": digest}, {"predecessor_sha256": "xyz"}, {}]})[
        "runs"
    ]
    assert [r["predecessor"] for r in got] == [digest, None, None]


def test_history_marks_carry_the_stored_participation():
    run = {
        "evaluators": [
            _entry("example-check", verdict="PASS"),
            _entry("example-offer", participation="instructional"),
            _entry("example-review", verdict="FAIL", participation="grading"),
        ]
    }
    (marks,) = _probe({"marks": [run]})["marks"]
    assert [(m["participation"], m["shows"]) for m in marks] == [
        (None, True),
        ("instructional", False),
        ("grading", True),
    ]


def _review(n: int, verdict: str | None = None, participation: str | None = None) -> dict:
    entry = _entry(f"example-review-{n}")
    if verdict is not None:
        entry["verdict"] = verdict
    if participation is not None:
        entry["participation"] = participation
    return entry


OFFER = _entry("example-review-offer", participation="instructional")


def _load(folder: Path) -> dict:
    return json.loads((folder / "run.json").read_text(encoding="utf-8"))


def _store(dest: Path) -> tuple[Path, str, str]:
    """A copy of the history example with fictional review entries added."""
    results = dest / "results"
    shutil.copytree(HISTORY, results)
    runs = sorted(p for p in (results / "runs").iterdir() if p.is_dir())
    twenty = [d for d in runs if _load(d)["trial"]["name"] == TWENTY]
    latest, earlier = twenty[-1], twenty[-3]
    legacy = twenty[-2]

    run = _load(latest)
    run["evaluators"].extend(
        [
            OFFER,
            _review(1, "FAIL", "grading"),
            _review(2, "PASS", "advisory"),
            _review(3, None, "advisory"),
            _review(4, "INCONCLUSIVE"),
        ]
    )
    run["verdict"] = "FAIL"
    run["automated_verdict"] = "PASS"
    run["predecessor_sha256"] = hashlib.sha256((legacy / "run.json").read_bytes()).hexdigest()
    run["revision"] = 2
    (latest / "run.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")

    run = _load(earlier)
    run["evaluators"].extend([OFFER, _review(1, "PASS", "advisory")])
    (earlier / "run.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")

    for folder in runs:
        save_run(results, folder)
    rebuild_index(results)
    check_conformance(results)
    return results, latest.name, legacy.name


def _chrome() -> str | None:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def test_results_4_8_fields_render_without_invented_verdicts(tmp_path: Path):
    chrome = _chrome()
    if chrome is None:
        pytest.skip("Chrome or Chromium is needed to render the pages")
    results, latest, legacy = _store(tmp_path)
    report = tmp_path / "report"
    assemble(results, report)
    subprocess.run([str(PRERENDER), str(report)], check=True, capture_output=True)

    handler = functools.partial(_Quiet, directory=str(report))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    try:
        done = subprocess.run(
            ["node", str(RENDER)],
            input=json.dumps(
                {
                    "chrome": chrome,
                    "base": f"http://127.0.0.1:{server.server_address[1]}/",
                    "run": latest,
                    "legacy": legacy,
                    "trial": TWENTY,
                }
            ),
            capture_output=True,
            text=True,
            timeout=150,
            check=False,
        )
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile, ignore_errors=True)
    assert done.returncode == 0, done.stderr
    facts = json.loads(done.stdout)

    run = facts["run"]
    # The revision's own stored verdict is the headline; the original automated
    # verdict is stated beside it, in the stored words.
    assert run["headline"] == "FAIL"
    assert run["automated"] == "Automated verdict: PASS"
    marks = {m["label"].split(",")[0]: m for m in run["marks"]}
    assert marks["Example review offer"]["pip"] is False
    assert "UNKNOWN" not in marks["Example review offer"]["label"]
    assert marks["Example review 1"]["pip"] is True
    assert marks["Example review 2"]["advisory"] is True
    assert marks["Example review 2"]["pip"] is True
    assert marks["Example review 3"]["advisory"] is True
    assert marks["Example review 3"]["pip"] is False
    assert marks["Example review 4"]["pip"] is True
    cards = {c["title"]: c for c in run["cards"]}
    assert cards["Example review offer"]["badge"] is None
    assert cards["Example review 1"]["badge"] == "FAIL"
    assert cards["Example review 2"] == {
        "title": "Example review 2",
        "badge": "PASS",
        "advisory": True,
    }
    assert cards["Example review 3"]["badge"] is None
    assert cards["Example review 3"]["advisory"] is True
    # Every evaluator keeps its panel, so its content stays reachable.
    assert run["panels"] == len(run["marks"]) == 8
    assert run["unknown"] is False
    assert PREDECESSOR_LABEL in run["provenance"]
    assert run["predecessorOutsideProvenance"] is False

    # Similar runs: one overall verdict per tile, no per-evaluator pip strip.
    assert run["tiles"], "similar runs tiles are drawn"
    for tile in run["tiles"]:
        assert tile["pips"] == 0
        assert tile["verdict"] in {"PASS", "FAIL", "INCONCLUSIVE"}
        assert tile["overflow"] is False
    assert run["tiles"][0]["verdict"] == "FAIL"

    legacy_run = facts["legacy"]
    assert legacy_run["automated"] is None
    assert PREDECESSOR_LABEL not in legacy_run["provenance"]
    assert all(m["pip"] for m in legacy_run["marks"])
    assert all(not m["advisory"] for m in legacy_run["marks"])
    # No repeat chip on this name? The sentence never puts a space before its period.
    for facts_run in (run, legacy_run):
        if facts_run["similarLine"]:
            assert " ." not in facts_run["similarLine"]

    history = facts["history"]
    assert history["unknown"] is False
    # Found by its marks, not its clock time, which follows the runner's zone.
    latest_row = next(r for r in history["rows"] if "Example review 1: FAIL" in r["marks"])
    labels = " | ".join(latest_row["marks"])
    assert "Example review offer" not in labels
    assert "Example review 3" not in labels
    assert "Example review 1: FAIL" in labels
    assert "Example review 2: PASS" in labels

    compare = facts["compare"]
    assert compare["unknown"] is False
    heads = [h.upper() for h in compare["heads"]]
    offer_col = heads.index("EXAMPLE REVIEW OFFER")
    review3_col = heads.index("EXAMPLE REVIEW 3")
    first = compare["rows"][0]
    assert first[offer_col]["marks"] == []
    assert first[offer_col]["text"] == ""
    assert first[review3_col]["marks"] == []
    assert first[heads.index("EXAMPLE REVIEW 1")]["marks"] == ["Example review 1: FAIL"]
    # A run without that evaluator still shows the dash.
    assert compare["rows"][1][offer_col]["text"] == "—"

    printed = facts["print"]["run"]
    assert printed["scripts"] == 0
    assert printed["headline"] == "FAIL"
    assert printed["automated"] == "Automated verdict: PASS"
    assert "UNKNOWN" not in printed["text"]
    assert "Advisory" in printed["text"]
    assert PREDECESSOR_LABEL.lower() in printed["text"].lower()
    badges = {b["title"]: b for b in printed["badges"]}
    assert badges["Example review offer"]["badge"] is None
    assert badges["Example review 2"]["advisory"] is True
    assert badges["Example review 3"]["badge"] is None
    pips = {p["label"].split(",")[0]: p["pip"] for p in printed["pips"]}
    assert pips["Example review offer"] is False

    printed_legacy = facts["print"]["legacy"]
    assert printed_legacy["automated"] is None
    assert PREDECESSOR_LABEL.lower() not in printed_legacy["text"].lower()
    assert "Advisory" not in printed_legacy["text"]
