# SPDX-License-Identifier: Apache-2.0
"""The Files card starts collapsed, opens when asked, and is open in print."""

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
PROBE = ROOT / "tests" / "files_probe.mjs"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
# A history-example run with similar runs and several files.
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


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def files(tmp_path_factory) -> dict:
    chrome = _chrome()
    site = assemble(HISTORY, tmp_path_factory.mktemp("files") / "site")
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
            pytest.fail("the files probe timed out")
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


def test_files_start_collapsed_with_their_count_but_stay_in_the_page(files):
    rest = files["atRest"]
    count = files["artifacts"]
    assert rest["tag"] == "DETAILS"
    assert rest["open"] is False
    assert rest["shown"] is False
    assert rest["summary"] == f"Files ({count})"
    assert rest["label"] == f"Files, {count} files"
    # Collapsed, not removed: every stored file is still in the HTML.
    assert rest["items"] == count


def test_the_run_details_note_opens_files_in_place(files):
    after = files["afterNote"]
    assert after["open"] is True and after["shown"] is True
    assert after["hash"] == f"#run={RUN_ID}"
    assert after["focusOnSummary"] is True


def test_a_link_to_evidence_opens_files_and_keeps_the_run_open(files):
    after = files["afterHash"]
    assert after["open"] is True
    assert after["hash"] == f"#run={RUN_ID}"
    assert after["title"] != "Run history"
    assert after["focusOnSummary"] is True


def test_print_opens_the_files_list(files):
    assert files["print"]["open"] is True
    assert files["print"]["items"] == files["artifacts"]
