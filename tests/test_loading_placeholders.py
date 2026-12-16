# SPDX-License-Identifier: Apache-2.0
"""Slow panels hold a sized place with a spinner while the rest of the page shows.

A small server holds back every file under runs/ (except the open run's own
run.json) until the probe releases it, so the waiting state is deterministic.
"""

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

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "loading_probe.mjs"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
# A run with similar runs and two evaluators in the history example.
RUN_ID = "01a257b4-5208-7ea2-9d26-934b484e73cf"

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


def _handler(
    site: Path, gate: threading.Event, app_gate: threading.Event, fail_state: dict[str, str]
):
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def end_headers(self) -> None:
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path in ("/__hold", "/__release"):
                if path == "/__hold":
                    gate.clear()
                else:
                    gate.set()
                self.send_response(204)
                self.end_headers()
                return
            if path in ("/__hold_app", "/__release_app"):
                if path == "/__hold_app":
                    app_gate.clear()
                else:
                    app_gate.set()
                self.send_response(204)
                self.end_headers()
                return
            if path in ("/__fail", "/__fail_all", "/__ok"):
                fail_state["mode"] = (
                    "none" if path == "/__ok" else ("all" if path == "/__fail_all" else "sub")
                )
                self.send_response(204)
                self.end_headers()
                return
            if path == "/app.js":
                app_gate.wait(timeout=20)
            if path.startswith("/runs/"):
                mode = fail_state["mode"]
                if mode == "all" or (mode == "sub" and path != f"/runs/{RUN_ID}/run.json"):
                    self.send_response(500)
                    self.end_headers()
                    return
                if path != f"/runs/{RUN_ID}/run.json":
                    gate.wait(timeout=20)
            super().do_GET()

    return functools.partial(Handler, directory=str(site))


@pytest.fixture(scope="module")
def loading(tmp_path_factory) -> dict:
    chrome = _chrome()
    site = assemble(HISTORY, tmp_path_factory.mktemp("loading") / "site")
    gate = threading.Event()
    gate.set()
    app_gate = threading.Event()
    app_gate.set()
    fail_state = {"mode": "none"}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(site, gate, app_gate, fail_state))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    probe = None
    try:
        payload = {
            "chrome": chrome,
            "profile": profile,
            "base": f"http://127.0.0.1:{server.server_address[1]}/",
            "run": RUN_ID,
            "trial": "unitree-g1-stock-mujoco-out-and-back-20",
            "filter": "out-and-back-20",
        }
        probe = subprocess.Popen(
            ["node", str(PROBE)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            process_group=0,
            env={**os.environ, "TZ": "Australia/Sydney"},
        )
        try:
            stdout, stderr = probe.communicate(json.dumps(payload), timeout=120)
        except subprocess.TimeoutExpired:
            pytest.fail("the loading probe timed out")
    finally:
        gate.set()
        app_gate.set()
        if probe is not None:
            try:
                os.killpg(probe.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            probe.wait()
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile, ignore_errors=True)
    assert probe.returncode == 0, stderr
    return json.loads(stdout)


def test_the_run_page_draws_what_run_json_holds_before_other_files_arrive(loading):
    held = loading["runHeld"]
    assert held["summary"] and held["files"] and held["provenance"] and held["storedReport"]
    assert held["similarCard"] is False
    assert held["ready"] is None


def test_each_slow_panel_holds_a_sized_place_with_an_accessible_spinner(loading):
    slots = {slot["status"]: slot for slot in loading["runHeld"]["slots"]}
    assert set(slots) == {
        "Loading evaluators\u2026",
        "Loading run details\u2026",
        "Loading similar runs\u2026",
    }
    for slot in slots.values():
        assert slot["busy"] == "true"
        assert slot["spinnerHidden"] == "true"
        assert slot["height"] >= 60
    assert "card" in slots["Loading similar runs\u2026"]["className"].split()


def test_the_placeholders_sit_where_their_cards_will_go(loading):
    order = loading["runHeld"]["order"]
    details = next(i for i, name in enumerate(order) if "run-details-loading" in name)
    similar = next(i for i, name in enumerate(order) if "similar-loading" in name)
    assert 0 < details < similar


def test_the_run_page_fills_in_and_leaves_no_placeholder(loading):
    done = loading["runDone"]
    assert done["busy"] == 0
    assert done["slots"] == 0
    assert done["similarCard"] is True
    assert done["marks"] > 0
    assert done["host"] is True


def test_history_rows_show_at_once_and_the_marks_hold_their_place(loading):
    held = loading["historyHeld"]
    assert held["rows"] > 0
    assert held["loadingMarks"] > 0
    assert held["readMissing"] == 0
    # Both cards, and the status line inside the runs card.
    assert held["busy"] == 3
    assert held["status"] == "Loading evaluator marks\u2026"
    assert held["ready"] is None


def test_history_fills_in_its_marks_and_keeps_what_the_reader_typed(loading):
    held, done = loading["historyHeld"], loading["historyDone"]
    assert done["loadingMarks"] == 0
    assert done["marks"] > 0
    assert done["busy"] == 0
    assert done["filter"] == "out-and-back-20"
    assert done["rows"] == held["rows"]


def test_compare_draws_both_cards_and_rows_at_once_and_fills_in_without_losing_sort(loading):
    held, done = loading["compareHeld"], loading["compareDone"]
    assert held["summary"] is True
    assert held["table"] is True
    assert held["rows"] > 0
    assert held["startedSort"] == "ascending"
    assert held["busy"] >= 2
    assert held["status"] == "Loading run details…"
    assert held["trendLoading"] is True
    assert held["ready"] is None
    assert done["busy"] == 0
    assert done["slots"] == 0
    assert done["marks"] > 0
    assert done["trendSvg"] is True
    assert done["rows"] == held["rows"]
    assert done["firstHref"] == held["firstHref"]
    assert done["startedSort"] == "ascending"
    assert done["focusedSort"] == "started"
    assert done["ready"] == "unitree-g1-stock-mujoco-out-and-back-20"


def test_failed_loads_replace_spinners_with_messages_across_views(loading):
    for view in (loading["runFailed"], loading["historyFailed"], loading["compareFailed"]):
        assert view["busy"] == 0
        assert view["slots"] == 0
        assert len(view["errors"]) > 0
        assert all(msg.startswith("Could not load ") for msg in view["errors"])
    assert any("similar runs" in msg for msg in loading["runFailed"]["errors"])
    assert loading["historyFailed"]["loadingMarks"] == 0
    assert loading["historyFailed"]["loadingMarksAfterFilter"] == 0
    assert loading["compareFailed"]["loadingSubs"] == 0
    assert loading["compareFailed"]["loadingCells"] == 0
    assert loading["compareFailed"]["loadingCellsAfterSort"] == 0
    assert loading["compareFailed"]["loadingTextLeft"] is False


def test_stage1_boot_renders_cards_before_app_js_and_preserves_state(loading):
    boot_run = loading["bootRunHeld"]
    assert boot_run["appStarted"] is False
    assert boot_run["summary"] is True
    assert boot_run["detailsLoading"] is True
    assert "badge-FAIL" in (boot_run["verdictClass"] or "")
    assert boot_run["timeTitle"] is not None
    assert loading["bootRunDone"]["ready"] == RUN_ID
    assert "badge-FAIL" in (loading["bootRunDone"]["verdictClass"] or "")
    assert loading["bootRunDone"]["lpFont"] is True
    assert loading["bootRunDone"]["busy"] == 0

    boot_hist = loading["bootHistoryHeld"]
    assert boot_hist["appStarted"] is False
    assert boot_hist["rows"] > 0
    assert boot_hist["filteredRows"] < boot_hist["rows"]
    assert loading["bootHistoryDone"]["filter"] == "out-and-back-20"
    assert loading["bootHistoryDone"]["busy"] == 0

    boot_cmp = loading["bootCompareHeld"]
    assert boot_cmp["appStarted"] is False
    assert boot_cmp["summary"] is True
    assert boot_cmp["rows"] > 0
    assert loading["bootCompareDone"]["startedSort"] == "descending"
    assert loading["bootCompareDone"]["findingsPressed"] == "true"
    assert loading["bootCompareDone"]["focusedSort"] == "started"
    assert loading["bootCompareDone"]["busy"] == 0


def test_reduced_motion_keeps_the_spinner_still_and_shows_it_at_once(loading):
    assert loading["reduced"] == {"spinner": "none", "inner": "none", "opacity": "1"}
    assert loading["motion"] == "lp-spin"
