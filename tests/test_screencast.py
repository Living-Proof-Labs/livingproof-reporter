# SPDX-License-Identifier: Apache-2.0
"""A run's stored screencast plays first inside Run details, labelled by its own title."""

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
PROBE = ROOT / "tests" / "screencast_probe.mjs"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
# The history-example run that stores a short test-pattern video.
RUN_ID = "01a257b4-5208-7ea2-9d26-934b484e73cf"
# A run of the same example with no video.
PLAIN_ID = "01a2528f-9800-7813-b02e-a68ef786e4d3"
VIDEO_PATH = "video/unitree-g1-stock-mujoco-out-and-back-20.webm"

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


def _stored(run_id: str) -> dict:
    return json.loads((HISTORY / "runs" / run_id / "run.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def shown(tmp_path_factory) -> dict:
    chrome = _chrome()
    site = assemble(HISTORY, tmp_path_factory.mktemp("screencast") / "site")
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(site)))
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
            "plain": PLAIN_ID,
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
            pytest.fail("the screencast probe timed out")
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
    return json.loads(stdout)


def test_the_fixture_stores_the_video_like_real_evidence():
    stored = [a for a in _stored(RUN_ID)["artifacts"] if a["role"] == "video"]
    assert [a["path"] for a in stored] == [VIDEO_PATH]
    assert stored[0]["media_type"] == "video/webm"
    assert stored[0]["title"] == "Trial video"
    assert not [a for a in _stored(PLAIN_ID)["artifacts"] if a["role"] == "video"]


def test_the_screencast_is_the_first_thing_in_run_details(shown):
    video = shown["video"]
    assert video["cardHeading"] == "Run details"
    assert video["afterHeading"] == "screencast"
    assert video["cardIndex"] == 1
    assert video["count"] == 1


def test_the_player_is_native_and_loads_only_metadata(shown):
    video = shown["video"]
    assert video["controls"] is True
    assert video["preload"] == "metadata"
    assert video["playsinline"] is True
    assert video["type"] == "video/webm"
    assert video["src"].endswith(f"/{RUN_ID}/{VIDEO_PATH}")
    assert abs(video["duration"] - 2) < 0.5


def test_the_player_is_labelled_by_the_stored_title_and_described_by_the_stored_description(shown):
    stored = next(a for a in _stored(RUN_ID)["artifacts"] if a["role"] == "video")
    assert shown["video"]["label"] == stored["title"]
    assert shown["video"]["describedBy"] == stored["description"]


def test_the_file_stays_in_files_and_the_player_links_it_as_a_fallback(shown):
    video = shown["video"]
    assert video["inFiles"] == 1
    assert video["fallback"] == video["src"]


def test_a_run_without_a_video_shows_no_player(shown):
    assert shown["plain"] == {"figures": 0, "details": True}
