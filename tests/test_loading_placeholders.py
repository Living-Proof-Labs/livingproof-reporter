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


def _handler(site: Path, gate: threading.Event):
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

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
            if path.startswith("/runs/") and path != f"/runs/{RUN_ID}/run.json":
                gate.wait(timeout=30)
            super().do_GET()

    return functools.partial(Handler, directory=str(site))


@pytest.fixture(scope="module")
def loading(tmp_path_factory) -> dict:
    chrome = _chrome()
    site = assemble(HISTORY, tmp_path_factory.mktemp("loading") / "site")
    gate = threading.Event()
    gate.set()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(site, gate))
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
            stdout, stderr = probe.communicate(json.dumps(payload), timeout=90)
        except subprocess.TimeoutExpired:
            pytest.fail("the loading probe timed out")
    finally:
        gate.set()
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
    assert done["hostHidden"] is False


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


def test_reduced_motion_keeps_the_spinner_still_and_shows_it_at_once(loading):
    assert loading["reduced"] == {"spinner": "none", "inner": "none", "opacity": "1"}
    assert loading["motion"] == "lp-spin"
