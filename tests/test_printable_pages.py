# SPDX-License-Identifier: Apache-2.0
"""Printable run pages (issue #104): prerendered from the live viewer in print
media and saved without scripts. The first acceptance criterion is checked
here: with JavaScript off, every verdict, finding, run detail, file link and
the Provenance is in the page itself."""

from __future__ import annotations

import functools
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
PRERENDER = ROOT / "tools" / "printable" / "prerender.mjs"
PROBE = Path(__file__).with_name("printable_probe.mjs")
EXAMPLES = ("history-example", "evaluator-views")
SAMPLE = "01a2528f-9800-7813-b02e-a68ef786e4d3"
HEX64 = re.compile(r"\b[0-9a-f]{64}\b")

pytestmark = pytest.mark.usefixtures("node")


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    message = "Chrome or Chromium is needed to prerender the printable pages"
    if os.environ.get("CI") == "true":
        pytest.fail(message + " (the GitHub ubuntu runner ships Google Chrome)")
    pytest.skip(message)


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:  # keep test output clean
        pass


def _node(script: Path, args: list[str], payload: dict | None = None) -> str:
    done = subprocess.run(
        ["node", str(script), *args],
        input=None if payload is None else json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.fixture(scope="module")
def printable(tmp_path_factory) -> dict:
    chrome = _chrome()
    site = tmp_path_factory.mktemp("printable")
    for example in EXAMPLES:
        assemble(ROOT / "fixtures" / "design" / example, site / example)
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    profile = tempfile.mkdtemp(prefix="reporter-print-")
    try:
        timings = {}
        for example in EXAMPLES:
            out = _node(
                PRERENDER,
                [
                    "--chrome",
                    chrome,
                    "--report",
                    str(site / example),
                    "--base",
                    base + example + "/",
                    "--profile",
                    profile,
                ],
            )
            timings[example] = json.loads(out)
        urls = []
        for example in EXAMPLES:
            index = json.loads((site / example / "index.json").read_text())
            urls += [f"{base}{example}/print/{run['id']}/" for run in index["runs"]]
        # The negative control: today's interactive page with scripts off.
        urls.append(base + "history-example/index.html")
        pages = json.loads(_node(PROBE, [], {"chrome": chrome, "profile": profile, "urls": urls}))
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile, ignore_errors=True)
    by_url = dict(zip(urls, pages, strict=True))
    return {"site": site, "base": base, "pages": by_url, "timings": timings}


def _runs(printable: dict):
    for example in EXAMPLES:
        report = printable["site"] / example
        for run in json.loads((report / "index.json").read_text())["runs"]:
            manifest = json.loads((report / run["manifest"]).read_text())
            page = printable["pages"][f"{printable['base']}{example}/print/{run['id']}/"]
            yield report, run, manifest, page


def _findings(report: Path, run: dict, manifest: dict) -> list[str]:
    folder = (report / run["manifest"]).parent
    texts = []
    for artifact in manifest.get("artifacts", []):
        if artifact.get("role") != "evaluator-result":
            continue
        result = json.loads((folder / artifact["path"]).read_text())
        for finding in (result.get("descriptor") or {}).get("findings") or []:
            texts.append(finding["text"])
    return texts


def test_every_run_has_a_printable_page_on_disk(printable):
    for report, run, _, _ in _runs(printable):
        page = report / "print" / run["id"] / "index.html"
        assert page.is_file(), page
        assert "<script" not in page.read_text()


def test_the_interactive_page_with_scripts_off_is_the_empty_shell(printable):
    shell = printable["pages"][printable["base"] + "history-example/index.html"]
    assert "Loading index.json" in shell["text"]
    assert "FAIL" not in shell["text"] and "Provenance" not in shell["text"]


def test_with_javascript_off_every_verdict_and_finding_is_in_the_page(printable):
    checked = 0
    for report, run, manifest, page in _runs(printable):
        text = page["text"]
        assert page["scripts"] == 0 and page["frames"] == 0
        assert manifest["verdict"] in text
        for evaluator in manifest.get("evaluators", []):
            assert evaluator["verdict"] in text, (run["id"], evaluator["id"])
        for finding in _findings(report, run, manifest):
            assert finding in text, (run["id"], finding)
            checked += 1
    assert checked > 0


def test_with_javascript_off_the_run_details_are_in_the_page(printable):
    for _, run, manifest, page in _runs(printable):
        text = page["text"]
        assert "H2 Run details" in page["headings"], run["id"]
        name = (manifest.get("trial") or {}).get("name") or run.get("trial")
        if name:
            # Once as the trial name; stored file paths under it do not count.
            alone = re.findall(r"(?<![/\w.-])" + re.escape(name) + r"(?![/\w.-])", text)
            assert len(alone) == 1, (run["id"], name)


def test_with_javascript_off_every_file_is_linked_to_a_file_that_exists(printable):
    for report, run, manifest, page in _runs(printable):
        hrefs = {link["href"] for link in page["links"]}
        page_dir = report / "print" / run["id"]
        run_dir = Path(run["manifest"]).parent
        for artifact in manifest.get("artifacts", []):
            href = "../../" + (run_dir / artifact["path"]).as_posix()
            assert href in hrefs, (run["id"], href)
            assert (page_dir / href).resolve().is_file()
        assert "../../" + run["manifest"] in hrefs


def test_with_javascript_off_provenance_is_in_the_page_with_full_digests(printable):
    for _, run, manifest, page in _runs(printable):
        text = page["text"]
        before, _, provenance = text.rpartition("Provenance")
        assert provenance, run["id"]
        assert not HEX64.search(before), run["id"]
        assert run["id"] in provenance
        stored = manifest["provenance"]
        assert stored["verifier_version"] in provenance
        assert stored["config_sha256"] in provenance
        for artifact in manifest.get("artifacts", []):
            assert artifact["sha256"] in provenance, (run["id"], artifact["path"])


def test_sections_are_real_headings_with_summary_first_and_provenance_last(printable):
    for _, run, _, page in _runs(printable):
        sections = [h[3:] for h in page["headings"] if h.startswith("H2 ")]
        assert sections[0] == "Summary", run["id"]
        assert sections[-1] == "Provenance", run["id"]
        assert "Run details" in sections and "Files" in sections
        assert page["headings"][0].startswith("H1 ")


def test_evaluator_views_fall_back_to_their_stored_fields_as_text(printable):
    seen = 0
    for _, run, _, page in _runs(printable):
        if "has its own interactive view" not in page["text"]:
            continue
        seen += 1
        # innerText follows text-transform, so compare labels case-blind.
        assert "all stored fields" in page["text"].lower()
        assert "Example Lantern Check" in page["text"]
    assert seen == 5


def test_the_page_title_names_the_scenario(printable):
    page = printable["pages"][f"{printable['base']}history-example/print/{SAMPLE}/"]
    assert page["title"].startswith("Unitree G1 stock MuJoCo out and back")
    assert "printable run report" in page["title"]
