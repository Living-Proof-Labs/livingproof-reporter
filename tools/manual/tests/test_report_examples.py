# SPDX-License-Identifier: Apache-2.0
"""Follow the rendered example and gallery links in a preview and at the Pages project path."""

import json
import re
from functools import partial
from html import unescape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urljoin
from urllib.request import urlopen

import pytest

ROOT = Path(__file__).resolve().parents[3]
HTML = ROOT / "artifacts/manual/html"
FICTION_LABEL = "Example data — fictional runs for design"
SYSTEM_CASES = (
    ("pass", "Passing"),
    ("fail", "Failing"),
    ("advisory", "Advisory"),
)
# slug, link text, whether the published report is labelled example data
GALLERY = (
    ("g1-hallway", "G1 hallway report", True),
    ("history-example", "History example report", True),
    ("evaluator-views", "Evaluator views example report", True),
)


def _open_report(home: str, links: dict[str, str], label: str, expected: str) -> str:
    (href,) = [href for href, text in links.items() if text == label]
    report = urljoin(home, href)
    assert report == urljoin(home, expected)
    with urlopen(report) as response:
        page = response.read()
    assert b"app.js" in page
    assert b'id="runs-list"' in page
    return report


def _published_runs(report: str, fixture: Path) -> list[dict]:
    with urlopen(urljoin(report, "index.json")) as response:
        index = response.read()
    assert index == (fixture / "index.json").read_bytes()
    runs = json.loads(index)["runs"]
    assert runs
    for entry in runs:
        manifest = entry["manifest"]
        with urlopen(urljoin(report, manifest)) as response:
            assert response.read() == (fixture / manifest).read_bytes()
    return runs


def _assert_fiction_label(report: str, fixture: Path, runs: list[dict]) -> None:
    found = False
    for entry in runs:
        folder = str(entry["manifest"]).rsplit("/", 1)[0]
        run = json.loads((fixture / entry["manifest"]).read_text(encoding="utf-8"))
        results = [
            artifact
            for artifact in run.get("artifacts", [])
            if artifact.get("role") == "evaluator-result"
        ]
        assert results
        for artifact in results:
            rel = f"{folder}/{artifact['path']}"
            with urlopen(urljoin(report, rel)) as response:
                body = response.read()
            assert body == (fixture / rel).read_bytes()
            found = found or FICTION_LABEL.encode() in body
    assert found


def _assert_printable(report: str, runs: list[dict]) -> None:
    """The CI step wrote a script-free printable page for every published run."""
    with urlopen(urljoin(report, "print/index.json")) as response:
        listed = json.loads(response.read())["runs"]
    assert sorted(listed) == sorted(entry["id"] for entry in runs)
    for run_id in listed:
        with urlopen(urljoin(report, f"print/{run_id}/")) as response:
            page = response.read()
        assert b"<script" not in page
        assert b"Provenance" in page
    # A reader without JavaScript finds print/ from the report itself, and
    # print/ links every run's page.
    with urlopen(report) as response:
        front = response.read().decode("utf-8")
    assert '<a href="print/">Printable version for reading without JavaScript</a>' in front
    assert '<link rel="alternate" type="text/html" href="print/"' in front
    with urlopen(urljoin(report, "print/")) as response:
        index = response.read().decode("utf-8")
    assert "<script" not in index
    for run_id in listed:
        assert f'<a href="{run_id}/">Run on ' in index


@pytest.mark.parametrize("prefix", ["", "livingproof-reporter/"])
def test_home_links_to_saved_results(tmp_path, prefix):
    if prefix:
        (tmp_path / prefix).symlink_to(HTML, target_is_directory=True)
    directory = tmp_path if prefix else HTML
    handler = partial(SimpleHTTPRequestHandler, directory=directory)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            home = f"http://127.0.0.1:{server.server_port}/{prefix}"
            with urlopen(home) as response:
                page = unescape(response.read().decode())
            links = dict(re.findall(r'<a href="([^"]+)">([^<]+ report)</a>', page))
            for case, label in SYSTEM_CASES:
                report = _open_report(home, links, f"{label} report", f"examples/{case}/")
                runs = _published_runs(report, ROOT / "fixtures/system-test" / case)
                _assert_printable(report, runs)
            assert FICTION_LABEL in page
            for slug, label, fiction in GALLERY:
                report = _open_report(home, links, label, f"gallery/{slug}/")
                runs = _published_runs(report, ROOT / "fixtures/design" / slug)
                _assert_printable(report, runs)
                if fiction:
                    _assert_fiction_label(report, ROOT / "fixtures/design" / slug, runs)
        finally:
            server.shutdown()
            thread.join()
