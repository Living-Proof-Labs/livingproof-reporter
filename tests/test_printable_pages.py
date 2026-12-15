# SPDX-License-Identifier: Apache-2.0
"""Printable run pages (issue #104): prerendered from the live viewer in print
media and saved without scripts. The first acceptance criterion is checked
here: with JavaScript off, every verdict, finding, run detail, file link and
the Provenance is in the page itself."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
PRERENDER = ROOT / "tools" / "printable" / "prerender.mjs"
PROBE = Path(__file__).with_name("printable_probe.mjs")
EXAMPLES = ("history-example", "evaluator-views")
SAMPLE = "01a2528f-9800-7813-b02e-a68ef786e4d3"
RICH_REVIEW = "01a26a00-0000-7000-8000-000000000007"
HEX64 = re.compile(r"\b[0-9a-f]{64}\b")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
READER_LINK = "Printable version for reading without JavaScript"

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


class _Page(HTMLParser):
    """What a reader that does not run JavaScript gets from a page: its links,
    its <link> tags and its text (scripts and styles left out)."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self.heads: list[dict] = []
        self.text: list[str] = []
        self._skip = 0
        self._href: str | None = None
        self._words: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "link":
            self.heads.append(attrs)
        elif tag == "a" and "href" in attrs:
            self._href, self._words = attrs["href"], []

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1
        elif tag == "a" and self._href is not None:
            self.links.append((" ".join("".join(self._words).split()), self._href))
            self._href = None

    def handle_data(self, data):
        if self._skip:
            return
        self.text.append(data)
        if self._href is not None:
            self._words.append(data)


def _fetch(url: str) -> _Page:
    # A plain HTTP GET: no browser, no JavaScript.
    with urllib.request.urlopen(url, timeout=30) as response:
        assert response.status == 200, url
        page = _Page()
        page.feed(response.read().decode("utf-8"))
    return page


def _no_js_walk(base: str, example: str) -> dict:
    """Fetch the report's index.html without JavaScript, follow its printable
    link to print/, and follow every run link from there."""
    report_url = f"{base}{example}/index.html"
    report = _fetch(report_url)
    found = [href for text, href in report.links if text == READER_LINK]
    walk = {"report": report, "link": found, "index": None, "runs": {}}
    if not found:
        return walk
    index_url = urllib.parse.urljoin(report_url, found[0])
    walk["index_url"] = index_url
    walk["index"] = _fetch(index_url)
    for text, href in walk["index"].links:
        if UUID.fullmatch(href.rstrip("/")):
            run_url = urllib.parse.urljoin(index_url, href)
            walk["runs"][href.rstrip("/")] = (text, run_url, _fetch(run_url))
    return walk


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
    run_url = f"{base}history-example/index.html#run={SAMPLE}"
    run_ready = f"document.documentElement.dataset.runReady === {json.dumps(SAMPLE)}"
    history_url = f"{base}history-example/index.html"
    history_ready = "document.querySelectorAll('.history-row').length > 0"
    live = [{"url": run_url, "ready": run_ready}, {"url": history_url, "ready": history_ready}]
    try:
        # Before the CI step: an assembled report alone has no printable pages.
        before = json.loads(_node(PROBE, [], {"chrome": chrome, "urls": [], "live": live}))["live"]
        walks_before = {example: _no_js_walk(base, example) for example in EXAMPLES}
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
        walks = {example: _no_js_walk(base, example) for example in EXAMPLES}
        urls = []
        for example in EXAMPLES:
            index = json.loads((site / example / "index.json").read_text())
            urls += [f"{base}{example}/print/{run['id']}/" for run in index["runs"]]
        # Exercise a pasted interactive gallery URL with scripts off.
        urls.append(f"{base}evaluator-views/index.html#run={RICH_REVIEW}")
        probed = json.loads(
            _node(PROBE, [], {"chrome": chrome, "profile": profile, "urls": urls, "live": live})
        )
        pages, after = probed["pages"], probed["live"]
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile, ignore_errors=True)
    by_url = dict(zip(urls, pages, strict=True))
    return {
        "site": site,
        "base": base,
        "pages": by_url,
        "timings": timings,
        "links_before": before,
        "links_after": after,
        "walks_before": walks_before,
        "walks": walks,
    }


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


def test_mcp_example_links_to_borrowed_binary_media(printable):
    report, run, manifest, _ = next(
        entry for entry in _runs(printable) if entry[2]["trial"]["name"] == "example-mcp-evaluator"
    )
    folder = (report / run["manifest"]).parent
    html = (report / "print" / run["id"] / "index.html").read_text()
    evidence = next(item for item in manifest["artifacts"] if item["role"] == "evidence-manifest")
    borrowed = json.loads((folder / evidence["path"]).read_text())["borrowed_media"]
    assert borrowed["source"].endswith("/47691149652/")
    assert "Neither file is evidence" in borrowed["note"]
    assert manifest["verdict"] == "INCONCLUSIVE"
    for role, signature, media_type in (
        ("x-borrowed-robot-observations", b"\x89MCAP0\r\n", "application/x-mcap"),
        ("x-borrowed-screencast", b"ftyp", "video/mp4"),
    ):
        artifact = next(item for item in manifest["artifacts"] if item["role"] == role)
        assert artifact["path"] in borrowed["files"]
        raw = (folder / artifact["path"]).read_bytes()
        assert signature in raw[:16]
        assert artifact["sha256"] == hashlib.sha256(raw).hexdigest()
        assert artifact["media_type"] == media_type
        assert role.replace("-", " ").capitalize() in html


def test_pasted_gallery_url_supplies_a_printable_route_with_javascript_off(printable):
    gallery = f"{printable['base']}evaluator-views/index.html#run={RICH_REVIEW}"
    shell = printable["pages"][gallery]
    assert "Reading without JavaScript?" in shell["text"]
    assert "#run=<run-id>" in shell["text"]
    assert "print/<run-id>/" in shell["text"]
    assert "Provenance" not in shell["text"]

    fragment = urllib.parse.urlsplit(gallery).fragment
    run_id = urllib.parse.parse_qs(fragment)["run"][0]
    print_url = urllib.parse.urljoin(gallery, f"print/{run_id}/")
    alternate = printable["pages"][print_url]
    assert alternate["scripts"] == 0
    assert "INCONCLUSIVE" in alternate["text"]
    assert any(link["href"].endswith(f"/{run_id}/run.json") for link in alternate["links"])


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
    assert seen == 6


def test_the_page_title_names_the_scenario(printable):
    page = printable["pages"][f"{printable['base']}history-example/print/{SAMPLE}/"]
    assert page["title"].startswith("Unitree G1 stock MuJoCo out and back")
    assert "printable run report" in page["title"]


def test_the_page_waits_for_similar_runs_to_read_every_sibling(printable):
    # Similar runs reads each sibling's findings after the run is drawn; the
    # prerender waits for the network to settle, so the counts are all there.
    text = printable["pages"][f"{printable['base']}history-example/print/{SAMPLE}/"]["text"]
    assert "4 findings now, 5 in the previous run" in text
    assert text.count(" findings") + text.count("no findings") >= 10


def test_without_the_ci_step_the_viewer_shows_no_printable_links(printable):
    run_page, history = printable["links_before"]
    assert run_page == []
    assert history == []


def test_after_the_ci_step_every_printable_link_leads_to_a_page(printable):
    run_page, history = printable["links_after"]
    assert run_page == [f"print/{SAMPLE}/"]
    index = json.loads((printable["site"] / "history-example" / "index.json").read_text())
    assert sorted(history) == sorted(f"print/{run['id']}/" for run in index["runs"])
    report = printable["site"] / "history-example"
    for href in history:
        assert (report / href / "index.html").is_file()


def test_the_ci_step_lists_exactly_the_pages_it_wrote(printable):
    for example in EXAMPLES:
        report = printable["site"] / example
        listed = json.loads((report / "print" / "index.json").read_text())["runs"]
        runs = sorted(run["id"] for run in json.loads((report / "index.json").read_text())["runs"])
        assert listed == runs
        assert sorted(p.parent.name for p in (report / "print").glob("*/index.html")) == runs


def test_the_files_note_links_to_the_pages_own_files_card(printable):
    # Vera's L1: "listed under Files" stays on the printable page.
    for report, run, _, page in _runs(printable):
        notes = [link for link in page["links"] if "listed under Files" in link["text"]]
        for link in notes:
            assert link["href"] == "#evidence", (run["id"], link["href"])
        if notes:
            html = (report / "print" / run["id"] / "index.html").read_text()
            assert 'id="evidence"' in html


def test_the_step_refuses_an_id_that_is_not_a_uuidv7(tmp_path):
    # Vera's L2: a hand-edited "../" id must not write outside the report.
    report = tmp_path / "deep" / "er" / "report"
    assemble(ROOT / "fixtures" / "design" / "g1-hallway", report)
    index_path = report / "index.json"
    index = json.loads(index_path.read_text())
    index["runs"].append({**index["runs"][0], "id": "../../../escape"})
    index_path.write_text(json.dumps(index))
    done = subprocess.run(
        # A real Chrome, so without the check the step would run and write.
        ["node", str(PRERENDER), "--report", str(report), "--chrome", _chrome()],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert not list(tmp_path.rglob("escape")), "a page was written outside the report"
    assert done.returncode == 1, done.stderr
    assert "not lowercase UUIDv7" in done.stderr
    assert '"../../../escape"' in done.stderr
    assert not (report / "print").exists()
    assert not list(tmp_path.rglob("escape"))


def test_a_video_becomes_a_link_to_its_file_and_keeps_its_caption(tmp_path):
    # PR 98 draws a <video> with a caption that links the file itself; the
    # saved page links the file in place of the player, and the caption's own
    # link still opens the file from print/<run-id>/.
    chrome = _chrome()
    run_dir = tmp_path / "runs" / SAMPLE
    run_dir.mkdir(parents=True)
    (run_dir / "clip.webm").write_bytes(b"\x1a\x45\xdf\xa3")
    (tmp_path / "index.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>t</title></head><body><main id='run-detail'>"
        f"<figure><video controls src='runs/{SAMPLE}/clip.webm'></video>"
        f"<figcaption><a href='runs/{SAMPLE}/clip.webm'>clip.webm</a> · video/webm"
        "<span> · 6 s · 640×480</span></figcaption></figure>"
        "<figure><video controls><source src='runs/x/other.mp4'></video></figure>"
        "<video controls></video></main></body></html>"
    )
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(_Quiet, directory=str(tmp_path))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        html = _node(
            PROBE.with_name("snapshot_probe.mjs"),
            [],
            {
                "chrome": chrome,
                "url": f"{host}index.html",
                "id": SAMPLE,
                "manifest": f"runs/{SAMPLE}/run.json",
            },
        )
        # The caption's link, followed from where the page is saved.
        caption = re.search(r"<figcaption><a href=\"([^\"]+)\">clip\.webm</a>", html)
        assert caption, html
        with urllib.request.urlopen(
            urllib.parse.urljoin(f"{host}print/{SAMPLE}/", caption.group(1))
        ) as response:
            assert response.status == 200
            assert response.read() == b"\x1a\x45\xdf\xa3"
    finally:
        server.shutdown()
        server.server_close()
    assert "<video" not in html
    assert f'<a href="../../runs/{SAMPLE}/clip.webm">Screencast video file</a>' in html
    assert '<a href="../../runs/x/other.mp4">Screencast video file</a>' in html
    assert f'<a href="../../runs/{SAMPLE}/clip.webm">clip.webm</a> · video/webm' in html
    assert " · 6 s · 640×480" in html
    assert html.count("Screencast video file") == 2


def test_an_evaluator_output_image_src_becomes_relative_to_the_saved_page(tmp_path):
    chrome = _chrome()
    run_dir = tmp_path / "runs" / SAMPLE / "evaluators" / "check"
    run_dir.mkdir(parents=True)
    (run_dir / "chart.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>',
        encoding="utf-8",
    )
    (tmp_path / "index.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>t</title></head><body><main id='run-detail'>"
        f"<figure class='evaluator-output'><img class='evaluator-output-image' "
        f"src='runs/{SAMPLE}/evaluators/check/chart.svg' alt='Chart'>"
        "<figcaption class='evaluator-output-description'>Timeline.</figcaption></figure>"
        "</main></body></html>",
        encoding="utf-8",
    )
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(_Quiet, directory=str(tmp_path))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        html = _node(
            PROBE.with_name("snapshot_probe.mjs"),
            [],
            {
                "chrome": chrome,
                "url": f"{host}index.html",
                "id": SAMPLE,
                "manifest": f"runs/{SAMPLE}/run.json",
            },
        )
        match = re.search(r'<img[^>]+src="([^"]+)"', html)
        assert match, html
        assert match.group(1) == f"../../runs/{SAMPLE}/evaluators/check/chart.svg"
        with urllib.request.urlopen(
            urllib.parse.urljoin(f"{host}print/{SAMPLE}/", match.group(1))
        ) as response:
            assert response.status == 200
            assert b"<svg" in response.read()
    finally:
        server.shutdown()
        server.server_close()


def test_without_the_ci_step_the_report_has_no_printable_link(printable):
    # Never a dead link: an assembled report alone does not point at print/.
    for example, walk in printable["walks_before"].items():
        assert walk["link"] == [], example
        assert not [h for h in walk["report"].heads if h.get("rel") == "alternate"], example


def test_a_no_javascript_fetch_of_the_report_finds_the_printable_version(printable):
    # Owner's question: a bot that reads the dynamic page is guaranteed to see
    # the printable version link. A plain GET of index.html gets it.
    for example, walk in printable["walks"].items():
        assert walk["link"] == ["print/"], example
        alternates = [h for h in walk["report"].heads if h.get("rel") == "alternate"]
        assert alternates == [
            {
                "rel": "alternate",
                "type": "text/html",
                "href": "print/",
                "title": READER_LINK,
                "data-printable-step": None,
            }
        ], example


def test_following_the_link_reaches_every_runs_printable_page(printable):
    for example, walk in printable["walks"].items():
        index = json.loads((printable["site"] / example / "index.json").read_text())
        assert sorted(walk["runs"]) == sorted(run["id"] for run in index["runs"]), example
        for run_id, (_, url, page) in walk["runs"].items():
            assert url == f"{printable['base']}{example}/print/{run_id}/"
            assert "Provenance" in "".join(page.text), url


def test_the_printable_index_names_runs_in_words_with_the_stored_verdict(printable):
    for example, walk in printable["walks"].items():
        index = json.loads((printable["site"] / example / "index.json").read_text())
        verdicts = {run["id"]: run["verdict"] for run in index["runs"]}
        text = " ".join("".join(walk["index"].text).split())
        assert "Printable run pages" in text
        assert "Dates and times are in UTC." in text
        assert not HEX64.search(text) and not UUID.search(text), example
        for run_id, (label, _, _) in walk["runs"].items():
            assert re.fullmatch(r"Run on \d{1,2} [A-Z][a-z]{2}( \d{4})?(, \d{2}:\d{2})?", label), (
                label
            )
        # Each run's line carries its verdict exactly as stored.
        html = (printable["site"] / example / "print" / "index.html").read_text()
        for run_id, verdict in verdicts.items():
            line = re.search(
                rf'<a href="{run_id}/">[^<]*</a> <span class="badge[^"]*">([^<]*)</span>', html
            )
            assert line and line.group(1) == verdict, run_id
    # The scenario names read as the viewer writes them.
    history = " ".join("".join(printable["walks"]["history-example"]["index"].text).split())
    assert "Unitree G1 stock MuJoCo hallway" in history


def test_every_printable_page_carries_the_reader_links(printable):
    # One nav, written by readers.mjs, on all three kinds of page: the place a
    # "For AI readers" link will go.
    for walk in printable["walks"].values():
        assert ("Interactive report", "../index.html") in walk["index"].links
        for run_id, (_, _, page) in walk["runs"].items():
            assert ("All printable runs", "../") in page.links, run_id
            assert (
                "Interactive version of this run",
                f"../../index.html#run={run_id}",
            ) in page.links


def test_the_reader_links_are_defined_in_one_place():
    # Adding an entry to SHARED reaches the report, print/ and every run page.
    script = (
        "import { SHARED, readerLinks } from "
        + json.dumps((PRERENDER.parent / "readers.mjs").as_uri())
        + ";"
        "SHARED.push({ text: 'For AI readers', href: 'docs/ai.html' });"
        "console.log(JSON.stringify(['report', 'index', 'run'].map((k) => readerLinks(k, 'r'))));"
    )
    done = subprocess.run(
        ["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True
    )
    report, index, run = json.loads(done.stdout)
    assert '<a href="docs/ai.html">For AI readers</a>' in report
    assert '<a href="../docs/ai.html">For AI readers</a>' in index
    assert '<a href="../../docs/ai.html">For AI readers</a>' in run


def test_binary_files_get_a_plain_text_hint(printable):
    # The sample run stores an MCAP recording; its printable page says what it
    # is and how to read it, next to the file.
    html = (printable["site"] / "history-example" / "print" / SAMPLE / "index.html").read_text()
    hint = "MCAP robot recording, readable with the mcap Python package"
    items = re.findall(r'<li class="file-item">.*?</li>', html, re.DOTALL)
    mcap = [item for item in items if "observations.mcap" in item]
    assert mcap and all(hint in item for item in mcap)
    assert all(hint not in item for item in items if ".mcap" not in item)


def test_same_day_runs_get_their_time_and_the_step_replaces_its_links(tmp_path):
    # Two runs of one scenario on one day: the index adds the clock time. The
    # step run twice leaves one link and one alternate, not two.
    chrome = _chrome()
    report = tmp_path / "report"
    assemble(ROOT / "fixtures" / "design" / "history-example", report)
    index_path = report / "index.json"
    index = json.loads(index_path.read_text())
    name = index["runs"][0]["trial"]["name"]
    pair = [run for run in index["runs"] if run["trial"]["name"] == name][:2]
    pair[0]["started_at"], pair[1]["started_at"] = "2026-12-11T09:06:00Z", "2026-12-11T14:30:00Z"
    index_path.write_text(json.dumps(index))
    for run in pair:
        _node(PRERENDER, ["--chrome", chrome, "--report", str(report), "--run", run["id"]])
    html = (report / "print" / "index.html").read_text()
    assert f'<a href="{pair[0]["id"]}/">Run on 11 Dec, 09:06</a>' in html
    assert f'<a href="{pair[1]["id"]}/">Run on 11 Dec, 14:30</a>' in html
    page = (report / "index.html").read_text()
    assert page.count('rel="alternate"') == 1
    assert page.count(READER_LINK) == 2  # the link text and the alternate's title
    assert page.count('<nav class="reader-links"') == 1


def test_a_video_file_gets_a_hint(tmp_path):
    chrome = _chrome()
    (tmp_path / "index.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>t</title></head><body>"
        "<header class='page-header'><h1>Report</h1><p class='subtitle'>s</p></header>"
        "<main id='run-detail'><ul>"
        f"<li class='file-item'><a href='runs/{SAMPLE}/clip.webm' title='clip.webm'>Screencast</a></li>"
        "<li class='file-item'><a href='runs/x/take' title='take'>Take</a>"
        "<span class='type-chip' title='video/mp4'>video</span></li>"
        "<li class='file-item'><a href='runs/x/notes.txt' title='notes.txt'>Notes</a></li>"
        "</ul></main></body></html>"
    )
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(_Quiet, directory=str(tmp_path))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        html = _node(
            PROBE.with_name("snapshot_probe.mjs"),
            [],
            {
                "chrome": chrome,
                "url": f"http://127.0.0.1:{server.server_address[1]}/index.html",
                "id": SAMPLE,
                "manifest": "",
            },
        )
    finally:
        server.shutdown()
        server.server_close()
    assert "WebM video, plays in a web browser or any video player" in html
    assert "MP4 video, plays in a web browser or any video player" in html  # by media type
    assert html.count('class="print-hint"') == 2
    # The run page's reader links sit under the header.
    assert '<nav class="reader-links"' in html


VIEW_RUN = "01a26a00-0000-7000-8000-000000000002"
VIEW_RESULT = f"runs/{VIEW_RUN}/evaluators/example-path-check/result.json"


def _dropping_server(directory: Path, path: str, times: int) -> ThreadingHTTPServer:
    """Serves `directory`, but closes the connection without an answer on the
    first `times` requests for `path` (Vera's loopback repro)."""
    left = {"n": times}

    class Dropping(_Quiet):
        def do_GET(self):
            if self.path.split("?")[0].lstrip("/") == path and left["n"] > 0:
                left["n"] -= 1
                self.close_connection = True
                return
            super().do_GET()

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Dropping, directory=str(directory))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _prerender_with_drops(tmp_path: Path, path: str, times: int, ci: bool, edit=None):
    chrome = _chrome()
    report = tmp_path / "report"
    assemble(ROOT / "fixtures" / "design" / "evaluator-views", report)
    if edit is not None:
        edit(report)
    server = _dropping_server(report, path, times)
    env = {key: value for key, value in os.environ.items() if key != "CI"}
    if ci:
        env["CI"] = "true"
    try:
        done = subprocess.run(
            [
                "node",
                str(PRERENDER),
                "--report",
                str(report),
                "--chrome",
                chrome,
                "--base",
                f"http://127.0.0.1:{server.server_address[1]}/",
                "--run",
                VIEW_RUN,
            ],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
            env=env,
        )
    finally:
        server.shutdown()
        server.server_close()
    page = report / "print" / VIEW_RUN / "index.html"
    listing = report / "print" / "index.json"
    assert listing.exists(), done.stderr
    return done, page, json.loads(listing.read_text())["runs"]


@pytest.mark.parametrize("path", ["evaluators/views.json", VIEW_RESULT])
def test_one_dropped_data_read_is_retried_and_the_page_is_complete(tmp_path, path):
    # Vera's M1: the viewer survives a failed views.json or evaluator-result
    # read and draws an incomplete page. The step must not save that one.
    done, page, listed = _prerender_with_drops(tmp_path, path, times=1, ci=True)
    assert done.returncode == 0, done.stderr
    assert listed == [VIEW_RUN]
    html = page.read_text()
    assert "Could not load the evaluator result" not in html
    assert html.count("has its own interactive view") == 1
    assert "a data read failed" in done.stderr and path in done.stderr


@pytest.mark.parametrize("ci", [False, True])
def test_a_read_that_keeps_failing_leaves_the_run_out(tmp_path, ci):
    # Three failed attempts: no page, not listed, a warning. In CI the step
    # fails, as it does for a missing Chrome.
    done, page, listed = _prerender_with_drops(tmp_path, VIEW_RESULT, times=99, ci=ci)
    assert done.returncode == (1 if ci else 0), done.stderr
    assert f"warning: {VIEW_RUN} left out: data reads failed three times" in done.stderr, (
        done.stderr
    )
    assert not page.exists()
    assert listed == []


QUOTED_ERROR = "Could not load the evaluator result: Failed to fetch"


def test_stored_evidence_quoting_a_fetch_error_still_builds(tmp_path):
    # Vera's L1 on PR 106: the viewer's "Failed to fetch" fallback must read
    # only the viewer's own error elements. A stored fact whose text is that
    # exact message is evidence, not a failed read.
    def quote_the_error(report: Path) -> None:
        result_path = report / VIEW_RESULT
        result = json.loads(result_path.read_text())
        result["descriptor"]["facts"][0]["detail"] = QUOTED_ERROR
        result_path.write_text(json.dumps(result))

    done, page, listed = _prerender_with_drops(tmp_path, "", times=0, ci=True, edit=quote_the_error)
    assert done.returncode == 0, done.stderr
    assert listed == [VIEW_RUN], done.stderr
    assert "a data read failed" not in done.stderr
    assert "left out" not in done.stderr
    html = page.read_text()
    # The quoted text is on the page, as stored, and is not one of the
    # viewer's error messages.
    assert QUOTED_ERROR in html
    assert 'class="evaluator-error"' not in html
