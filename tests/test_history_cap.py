# SPDX-License-Identifier: Apache-2.0
"""Run history says "Latest N runs, more available" only when its index says so."""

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
PROBE = ROOT / "tests" / "history_cap_probe.mjs"
HISTORY_TS = ROOT / "viewer" / "src" / "history.ts"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
# A history-example run with similar runs, and its scenario.
RUN_ID = "01a257b4-5208-7ea2-9d26-934b484e73cf"
TRIAL = "unitree-g1-stock-mujoco-out-and-back-20"
COUNT = 24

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


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def _descriptor(**fields) -> dict:
    """The keys livingproof-results 4.4.0 writes beside `runs`."""
    return {
        "producer": {"name": "livingproof-results", "version": "4.4.0"},
        "source": {"kind": "github-artifacts", "location": "Living-Proof-Labs/example"},
        "generated_at": "2026-12-16T05:00:00Z",
        "count": COUNT,
        **fields,
    }


# Each site is the history example with its index.json described a different way.
INDEXES = {
    # The loader asked for 24 and found a 25th: the list is cut off.
    "capped": _descriptor(limit=COUNT, more_available=True),
    # Asked for 30 and found 24: the whole list.
    "under": _descriptor(limit=30, more_available=False),
    # Exactly the limit, and nothing beyond it.
    "at_limit": _descriptor(limit=COUNT, more_available=False),
    # No limit asked for, as published indexes say until the limit is passed on.
    "no_limit": _descriptor(limit=None, more_available=False),
    # An index written before the descriptor.
    "older": {},
}


@pytest.fixture(scope="module")
def counted(tmp_path_factory) -> dict:
    chrome = _chrome()
    built = assemble(HISTORY, tmp_path_factory.mktemp("cap") / "site")
    runs = json.loads((built / "index.json").read_text(encoding="utf-8"))["runs"]
    assert len(runs) == COUNT
    # One server, one folder per site.
    root = tmp_path_factory.mktemp("sites")
    for name, fields in INDEXES.items():
        shutil.copytree(built, root / name)
        (root / name / "index.json").write_text(
            json.dumps({"runs": runs, **fields}), encoding="utf-8"
        )
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sites = {name: f"http://127.0.0.1:{server.server_address[1]}/{name}/" for name in INDEXES}
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    probe = None
    try:
        payload = {
            "chrome": chrome,
            "profile": profile,
            "sites": sites,
            "run": RUN_ID,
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
            stdout, stderr = probe.communicate(json.dumps(payload), timeout=120)
        except subprocess.TimeoutExpired:
            pytest.fail("the history cap probe timed out")
    finally:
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
    facts = json.loads(stdout)
    # A page opened again after a dropped first read is fine, but not every one.
    assert facts.pop("reopened") < len(INDEXES)
    return facts


NOTE = f"Counted from the latest {COUNT} runs; more runs are available."


def test_a_cut_off_history_says_so_next_to_its_count(counted):
    site = counted["capped"]
    assert site["span"].startswith(f"Latest {COUNT} runs, more available, ")
    assert site["count"] == f"Latest {COUNT} runs, more available"


def test_compare_and_similar_runs_say_their_counts_come_from_a_cut_off_list(counted):
    site = counted["capped"]
    assert site["compareNotes"] == [NOTE]
    assert site["similarNotes"] == [NOTE]


@pytest.mark.parametrize("name", ["under", "at_limit", "no_limit", "older"])
def test_a_whole_history_shows_the_plain_count(counted, name):
    site = counted[name]
    assert site["span"].startswith(f"{COUNT} runs, ")
    assert site["count"] == f"{COUNT} runs"
    assert "more available" not in json.dumps(site)
    assert site["historyNotes"] == site["compareNotes"] == site["similarNotes"] == []
    # Similar runs reads as before.
    assert site["similarLine"] == counted["older"]["similarLine"]


def test_the_cap_needs_more_available_true_and_a_whole_limit():
    script = (
        "import { historyCap, historyCountText } from " + json.dumps(HISTORY_TS.as_uri()) + ";\n"
        "const cases = [null, 7, {}, {limit: null, more_available: true}, {limit: 20},"
        " {limit: 20, more_available: false}, {limit: 20, more_available: 'true'},"
        " {limit: 2.5, more_available: true}, {limit: 0, more_available: true},"
        " {limit: '20', more_available: true}, {limit: 20, more_available: true}];\n"
        "process.stdout.write(JSON.stringify({caps: cases.map(historyCap),"
        " texts: [historyCountText(20, 20), historyCountText(1, 1), historyCountText(20, null), historyCountText(1, null)]}));"
    )
    done = subprocess.run(
        ["node", "--experimental-strip-types", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["caps"] == [None] * 10 + [20]
    assert out["texts"] == [
        "Latest 20 runs, more available",
        "Latest run, more available",
        "20 runs",
        "1 run",
    ]
