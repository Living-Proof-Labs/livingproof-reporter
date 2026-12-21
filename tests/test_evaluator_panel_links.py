# SPDX-License-Identifier: Apache-2.0
"""Verify shareable evaluator panel links and evaluator-ID hash routing."""

import functools
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from livingproof_results import (
    ROLE_EVALUATOR_RESULT,
    ROLE_REVIEW_INSTRUCTIONS,
    ROLE_VIDEO,
    RunWriter,
    save_run,
)

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "evaluator_panel_links_probe.mjs"
SNAPSHOT = ROOT / "tools" / "printable" / "snapshot.mjs"
TRIAL = "unitree-g1-stock-mujoco-hallway"
RUN_ID = "01a28d38-7459-73e7-89f9-c6690091cda0"
STACKED_RUN_ID = "01a28d39-7459-73e7-89f9-c6690091cda1"
OTHER_RUN_ID = "01a28d37-7459-73e7-89f9-c6690091cda2"
AUTO_ID = "automated-check"
FIRST_REVIEW_ID = "review-alpha-1"
SECOND_REVIEW_ID = "review-beta-2"
STACKED_REVIEW_ID = "review-gamma-3"
SHARED_LABEL = "Agent Review"
REVIEW_PATH = f"evaluators/{AUTO_ID}/output/review-instructions.md"

pytestmark = pytest.mark.usefixtures("node")


def _chrome() -> str:
    for name in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
    ):
        found = shutil.which(name)
        if found:
            return found
    message = "Chrome or Chromium is needed to verify evaluator panel links"
    if os.environ.get("CI") == "true":
        pytest.fail(message + " (the GitHub ubuntu runner ships Google Chrome)")
    pytest.skip(message)


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def _write_run(
    store: Path,
    work: Path,
    run_id: str,
    started_at: str,
    evaluators: list[tuple[str, str, str, str]],
    *,
    include_extras: bool = False,
) -> None:
    src = work.parent / f"src-{run_id}"
    src.mkdir(parents=True, exist_ok=True)
    writer = RunWriter(work, run_id=run_id)
    for evaluator_id, title, verdict, summary in evaluators:
        result = {
            "format": "livingproof-evaluator-result/2.0.0",
            "evaluator": {"id": evaluator_id, "version": "1.0.0"},
            "verdict": verdict,
            "descriptor": {
                "title": title,
                "purpose": f"Stored result for {evaluator_id}.",
                "success_copy": summary,
            },
        }
        result_file = src / f"{evaluator_id}-result.json"
        result_file.write_text(json.dumps(result) + "\n", encoding="utf-8")
        writer.add_file(
            result_file,
            ROLE_EVALUATOR_RESULT,
            title=title,
            description=f"Stored result for {evaluator_id}.",
            producer=evaluator_id,
            dest=f"evaluators/{evaluator_id}/result.json",
        )
        writer.add_evaluator(
            evaluator_id,
            title=title,
            version="1.0.0",
            verdict=verdict,
            result_format="livingproof-evaluator-result/2.0.0",
        )
    if include_extras:
        guide_file = src / "review-instructions.md"
        guide_file.write_bytes(b"# Review instructions\n")
        writer.add_file(
            guide_file,
            ROLE_REVIEW_INSTRUCTIONS,
            title="Evaluate with Dot",
            description="Standalone review instructions.",
            producer=AUTO_ID,
            dest=REVIEW_PATH,
        )
        video_file = src / "screencast.mp4"
        video_file.write_bytes(b"")
        writer.add_file(
            video_file,
            ROLE_VIDEO,
            title="Hallway clip",
            description="Recorded hallway video.",
            producer="verifier",
            dest="videos/screencast.mp4",
        )
    overall = "PASS"
    writer.finish(trial=TRIAL, verdict=overall, started_at=started_at)
    save_run(store, work)


def _run_probe(multi_site: Path, single_site: Path, invalid_site: Path) -> dict:
    chrome = _chrome()
    multi_srv = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(_Quiet, directory=str(multi_site))
    )
    single_srv = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(_Quiet, directory=str(single_site))
    )
    invalid_srv = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(_Quiet, directory=str(invalid_site))
    )
    for srv in (multi_srv, single_srv, invalid_srv):
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    probe = None
    try:
        payload = {
            "chrome": chrome,
            "profile": profile,
            "multiBase": f"http://127.0.0.1:{multi_srv.server_address[1]}/",
            "singleBase": f"http://127.0.0.1:{single_srv.server_address[1]}/",
            "invalidBase": f"http://127.0.0.1:{invalid_srv.server_address[1]}/",
            "runId": RUN_ID,
            "stackedRunId": STACKED_RUN_ID,
            "otherRunId": OTHER_RUN_ID,
            "firstId": FIRST_REVIEW_ID,
            "secondId": SECOND_REVIEW_ID,
            "stackedId": STACKED_REVIEW_ID,
            "sharedLabel": SHARED_LABEL,
            "reviewHref": f"runs/{RUN_ID}/{REVIEW_PATH}",
            "trial": TRIAL,
        }
        probe = subprocess.Popen(
            ["node", str(PROBE)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            process_group=0,
        )
        try:
            stdout, stderr = probe.communicate(json.dumps(payload), timeout=90)
        except subprocess.TimeoutExpired:
            pytest.fail("the evaluator panel links probe timed out")
    finally:
        if probe is not None:
            try:
                os.killpg(probe.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            probe.wait()
        for srv in (multi_srv, single_srv, invalid_srv):
            srv.shutdown()
            srv.server_close()
        shutil.rmtree(profile, ignore_errors=True)
    assert probe.returncode == 0, stderr
    return json.loads(stdout)


@pytest.fixture(scope="module")
def panel_facts(tmp_path_factory) -> dict:
    multi_src = tmp_path_factory.mktemp("panel_links_multi_src")
    single_src = tmp_path_factory.mktemp("panel_links_single_src")
    work_root = tmp_path_factory.mktemp("panel_links_work")
    base_evaluators = [
        (AUTO_ID, "Automated Check", "PASS", "All automated checks passed."),
        (FIRST_REVIEW_ID, SHARED_LABEL, "PASS", "First review note."),
        (SECOND_REVIEW_ID, SHARED_LABEL, "INCONCLUSIVE", "Second review note."),
    ]
    stacked_evaluators = [
        (STACKED_REVIEW_ID, SHARED_LABEL, "PASS", "Later stacked review."),
        *base_evaluators,
    ]
    _write_run(
        multi_src,
        work_root / "multi-run",
        RUN_ID,
        "2026-12-18T10:00:00Z",
        base_evaluators,
        include_extras=True,
    )
    _write_run(
        multi_src,
        work_root / "stacked-run",
        STACKED_RUN_ID,
        "2026-12-18T11:00:00Z",
        stacked_evaluators,
        include_extras=False,
    )
    _write_run(
        multi_src,
        work_root / "other-run",
        OTHER_RUN_ID,
        "2026-12-18T09:00:00Z",
        [(AUTO_ID, "Automated Check", "PASS", "Earlier run.")],
    )
    _write_run(
        single_src,
        work_root / "single-run",
        RUN_ID,
        "2026-12-18T10:00:00Z",
        base_evaluators,
        include_extras=True,
    )
    multi_site = assemble(multi_src, tmp_path_factory.mktemp("panel_links_multi_site"))
    single_site = assemble(single_src, tmp_path_factory.mktemp("panel_links_single_site"))
    invalid_site = tmp_path_factory.mktemp("panel_links_invalid_site")
    shutil.copytree(multi_site, invalid_site, dirs_exist_ok=True)
    invalid_run = invalid_site / "runs" / RUN_ID / "run.json"
    stored = json.loads(invalid_run.read_text(encoding="utf-8"))
    stored["format"] = "livingproof-run-result/0.0.0"
    invalid_run.write_text(json.dumps(stored) + "\n", encoding="utf-8")
    return _run_probe(multi_site, single_site, invalid_site)


def test_fresh_load_opens_and_focuses_exact_evaluator_id_without_media_play(
    panel_facts,
):
    fresh = panel_facts["freshSecond"]
    assert fresh["openIds"] == [SECOND_REVIEW_ID]
    assert fresh["shownPanels"] == 1
    assert fresh["landedIds"] == [SECOND_REVIEW_ID]
    assert fresh["focusedId"] == SECOND_REVIEW_ID
    assert fresh["focusedIsMark"] is True
    assert fresh["videoPaused"] is True
    assert fresh["videoTime"] == 0
    assert fresh["videoPlays"] == 0
    # Evaluate with Dot stays pointed at the standalone evidence artifact URL.
    assert fresh["reviewText"] == "Evaluate with Dot"
    assert fresh["reviewHref"] == f"runs/{RUN_ID}/{REVIEW_PATH}"


def test_shareable_panel_links_distinguish_same_label_reviews(panel_facts):
    links = panel_facts["freshSecond"]["shareLinks"]
    assert len(links) == 3
    assert [item["href"] for item in links] == [
        f"#run={RUN_ID}&evaluator={AUTO_ID}",
        f"#run={RUN_ID}&evaluator={FIRST_REVIEW_ID}",
        f"#run={RUN_ID}&evaluator={SECOND_REVIEW_ID}",
    ]
    assert links[1]["ariaLabel"] == f"Link to {SHARED_LABEL} ({FIRST_REVIEW_ID})"
    assert links[2]["ariaLabel"] == f"Link to {SHARED_LABEL} ({SECOND_REVIEW_ID})"
    assert links[1]["copyLabel"] == f"Copy link to {SHARED_LABEL} ({FIRST_REVIEW_ID})"
    assert links[2]["copyLabel"] == f"Copy link to {SHARED_LABEL} ({SECOND_REVIEW_ID})"
    assert panel_facts["afterShareClick"]["hash"] == f"#run={RUN_ID}&evaluator={FIRST_REVIEW_ID}"
    assert panel_facts["afterShareClick"]["openIds"] == [FIRST_REVIEW_ID]
    assert panel_facts["afterShareClick"]["focusedId"] == FIRST_REVIEW_ID
    assert panel_facts["afterShareBack"]["hash"] == f"#run={RUN_ID}"
    assert panel_facts["afterShareBack"]["openIds"] == []


def test_back_and_forward_switch_evaluators_without_reloading_run(panel_facts):
    assert panel_facts["hashToFirst"]["openIds"] == [FIRST_REVIEW_ID]
    assert panel_facts["hashToFirst"]["focusedId"] == FIRST_REVIEW_ID
    assert panel_facts["hashToFirst"]["sameNode"] is True
    assert panel_facts["hashToRunOnly"]["openIds"] == []
    assert panel_facts["hashToRunOnly"]["shownPanels"] == 0
    assert panel_facts["hashToRunOnly"]["sameNode"] is True
    assert panel_facts["afterBackToFirst"]["openIds"] == [FIRST_REVIEW_ID]
    assert panel_facts["afterBackToFirst"]["focusedId"] == FIRST_REVIEW_ID
    assert panel_facts["afterBackToFirst"]["sameNode"] is True
    assert panel_facts["afterBackToSecond"]["openIds"] == [SECOND_REVIEW_ID]
    assert panel_facts["afterBackToSecond"]["focusedId"] == SECOND_REVIEW_ID
    assert panel_facts["afterBackToSecond"]["sameNode"] is True
    assert panel_facts["afterForwardToFirst"]["openIds"] == [FIRST_REVIEW_ID]
    assert panel_facts["afterForwardToFirst"]["focusedId"] == FIRST_REVIEW_ID
    assert panel_facts["afterForwardToFirst"]["sameNode"] is True


def test_stacked_review_does_not_shift_earlier_evaluator_links(panel_facts):
    stacked_first = panel_facts["stackedFirst"]
    assert stacked_first["evaluatorIds"][0] == STACKED_REVIEW_ID
    assert stacked_first["openIds"] == [FIRST_REVIEW_ID]
    assert stacked_first["focusedId"] == FIRST_REVIEW_ID
    stacked_new = panel_facts["stackedNew"]
    assert stacked_new["openIds"] == [STACKED_REVIEW_ID]
    assert stacked_new["focusedId"] == STACKED_REVIEW_ID


def test_unknown_id_display_label_and_compare_link_behave_safely(panel_facts):
    assert panel_facts["unknown"]["openIds"] == []
    assert panel_facts["unknown"]["shownPanels"] == 0
    assert panel_facts["unknown"]["landedIds"] == []
    assert panel_facts["byDisplayLabel"]["openIds"] == []
    assert panel_facts["byDisplayLabel"]["shownPanels"] == 0
    assert panel_facts["malformedEval"]["openIds"] == []
    assert panel_facts["malformedEval"]["shownPanels"] == 0
    assert panel_facts["duplicateEval"]["openIds"] == []
    assert panel_facts["duplicateEval"]["shownPanels"] == 0
    assert panel_facts["compareTitle"] == "Compare runs"


def test_single_run_report_supports_evaluator_links_and_ignores_other_run(
    panel_facts,
):
    assert panel_facts["singleByRunAndEval"]["openIds"] == [SECOND_REVIEW_ID]
    assert panel_facts["singleByRunAndEval"]["focusedId"] == SECOND_REVIEW_ID
    assert panel_facts["singleBareEval"]["openIds"] == [FIRST_REVIEW_ID]
    assert panel_facts["singleBareEval"]["focusedId"] == FIRST_REVIEW_ID
    assert panel_facts["singleBack"]["openIds"] == [SECOND_REVIEW_ID]
    assert panel_facts["singleWrongRun"]["openIds"] == []


def test_narrow_reduced_motion_print_and_snapshot_rules(panel_facts):
    assert panel_facts["narrow"]["scrollWidth"] <= panel_facts["narrow"]["innerWidth"]
    assert panel_facts["reducedMotion"]["landedAnimation"] == "none"
    assert panel_facts["print"]["shownPanels"] == 3
    assert panel_facts["print"]["shareLinks"][0]["actionsDisplay"] == "none"
    snapshot_src = SNAPSHOT.read_text(encoding="utf-8")
    assert ".eval-panel-actions" in snapshot_src


def test_panel_link_while_schema_check_pending_keeps_load_signals(panel_facts):
    valid = panel_facts["heldSchemaValid"]
    assert valid["before"] == {"ready": None, "failed": None}
    assert valid["duringOpenIds"] == [FIRST_REVIEW_ID]
    assert valid["duringHash"] == f"#run={RUN_ID}&evaluator={FIRST_REVIEW_ID}"
    assert valid["after"]["ready"] == RUN_ID
    assert valid["after"]["failed"] is None

    invalid = panel_facts["heldSchemaInvalid"]
    assert invalid["before"] == {"ready": None, "failed": None}
    assert invalid["duringOpenIds"] == [FIRST_REVIEW_ID]
    # The unsupported run format is still rejected once the held schema arrives.
    assert invalid["after"]["failed"] == RUN_ID
    assert invalid["after"]["ready"] is None
    assert invalid["after"]["panels"] == 0
