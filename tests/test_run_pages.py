# SPDX-License-Identifier: Apache-2.0
"""Per-run pages: static HTML a fetch can read without running JavaScript."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

import pytest

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "tools" / "printable" / "run-pages.mjs"
VIEWS = ROOT / "fixtures" / "design" / "evaluator-views"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
PASS_ID = "01a26a00-0000-7000-8000-000000000001"
FAIL_ID = "01a238ca-cac0-78b5-a7a7-67c76fb008f8"
CAVEAT = "Fixture evidence, not robot safety certification."

pytestmark = pytest.mark.usefixtures("node")


def _generate(report: Path) -> None:
    done = subprocess.run(
        ["node", str(GENERATOR), "--report", str(report)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr


def _serve(directory: Path):
    handler = partial(SimpleHTTPRequestHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def test_a_fetch_without_javascript_contains_the_verdict_and_id(tmp_path):
    report = tmp_path / "report"
    assemble(VIEWS, report)
    # The print page is written by the same CI step, before these pages.
    printed = report / "print" / PASS_ID / "index.html"
    printed.parent.mkdir(parents=True)
    printed.write_text("<!doctype html><title>print</title>\n", encoding="utf-8")
    _generate(report)
    server = _serve(report)
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}/"
        with urlopen(base + f"run/{PASS_ID}/", timeout=30) as response:
            assert response.status == 200
            page = response.read().decode("utf-8")
        with urlopen(base, timeout=30) as response:
            index = response.read().decode("utf-8")
    finally:
        server.shutdown()
        server.server_close()

    assert "PASS" in page
    assert PASS_ID in page
    assert "example-lantern-pass" in page
    assert "Saved decision" in page
    assert "Stored decisions; no regrading." in page
    assert CAVEAT in page
    assert "Environment and revision" in page
    assert "Incompatible environments and revisions remain separate." in page
    assert "Metrics" in page
    assert "Notes" in page
    assert "All five made-up lamps were lit in this example." in page
    assert f'href="../../print/{PASS_ID}/"' in page
    assert "<h1>example-lantern-pass</h1>" in page
    assert 'name="description"' in page
    assert 'href="../../style.css"' in page
    assert 'src="../../app.js"' in page
    assert 'id="theme-dark"' in page
    assert "<header" in page and "<main" in page and "<footer" in page

    assert f'href="run/{PASS_ID}/"' in index
    assert f'href="print/{PASS_ID}/"' in index
    assert PASS_ID in index
    assert "PASS" in index
    assert "example-lantern-pass" in index
    assert "2026-12-11T01:00:00Z" in index
    assert "11 Dec 2026, 01:00 UTC" in index
    assert "Loading index.json" not in index


def test_the_run_page_alternate_link_points_at_that_runs_print_page(tmp_path):
    # prerender adds a rel=alternate link to print/ on the report index. On
    # run/<id>/ that same tag has to name this run's printable page.
    report = tmp_path / "report"
    assemble(VIEWS, report)
    printed = report / "print" / PASS_ID / "index.html"
    printed.parent.mkdir(parents=True)
    printed.write_text("<!doctype html><title>print</title>\n", encoding="utf-8")
    index = report / "index.html"
    html = index.read_text(encoding="utf-8")
    alternate = (
        '<link rel="alternate" type="text/html" href="print/" '
        'title="Printable version for reading without JavaScript" data-printable-step>'
    )
    index.write_text(html.replace("</head>", f"  {alternate}\n</head>"), encoding="utf-8")
    _generate(report)
    page = (report / "run" / PASS_ID / "index.html").read_text(encoding="utf-8")
    assert (
        '<link rel="alternate" type="text/html" '
        f'href="../../print/{PASS_ID}/" '
        'title="Printable version for reading without JavaScript" data-printable-step>'
    ) in page
    assert 'href="../../print/"' not in page
    assert 'href="print/"' not in page
    # The report index keeps the folder link.
    assert 'href="print/"' in (report / "index.html").read_text(encoding="utf-8")


ADVISORY_ID = "01a26a00-0000-7000-8000-000000000003"
REPLAY_ID = "01a26a00-0000-7000-8000-000000000004"
FAIL_LANTERN = "01a26a00-0000-7000-8000-000000000002"


def test_a_run_page_links_to_the_previous_and_next_run_not_every_run(tmp_path):
    report = tmp_path / "report"
    assemble(VIEWS, report)
    _generate(report)
    page = (report / "run" / ADVISORY_ID / "index.html").read_text(encoding="utf-8")
    assert '<nav class="run-pager" aria-label="Run navigation"' in page
    assert 'href="../../index.html">All runs</a>' in page
    assert f'rel="prev" href="../{FAIL_LANTERN}/"' in page
    assert "Previous run" in page
    assert "example-lantern-fail" in page
    assert "11 Dec 2026, 02:00 UTC" in page
    assert ">FAIL</span>" in page
    assert f'rel="next" href="../{REPLAY_ID}/"' in page
    assert "Next run" in page
    assert "example-lantern-replay" in page
    assert "11 Dec 2026, 04:00 UTC" in page
    # The other lantern runs are not listed on this page.
    assert "example-lantern-pass" not in page
    assert "example-lantern-media" not in page
    assert 'id="run-switch" class="card run-switch" hidden' in page
    earliest = (report / "run" / PASS_ID / "index.html").read_text(encoding="utf-8")
    assert "Previous run" not in earliest
    assert f'rel="next" href="../{FAIL_LANTERN}/"' in earliest


def test_metrics_come_from_stored_facts(tmp_path):
    report = tmp_path / "report"
    assemble(HISTORY, report)
    _generate(report)
    page = (report / "run" / FAIL_ID / "index.html").read_text(encoding="utf-8")
    assert "FAIL" in page
    assert FAIL_ID in page
    assert "Finishes within the allowed time" in page
    assert "The fictional walk took longer than its allowance." in page
    assert "Revision" in page
    assert "9c41e07" in page
    # No printable page was written, so the run page does not link to one.
    assert "print/" not in page


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    message = "Chrome or Chromium is needed to check the run page with JavaScript"
    if os.environ.get("CI") == "true":
        pytest.fail(message)
    pytest.skip(message)


def test_javascript_leaves_the_prerendered_run_in_place(tmp_path):
    # The app used to clear the prerendered run and draw the history list
    # while it fetched. The static article has to still be the page after
    # the script has started.
    chrome = _chrome()
    report = tmp_path / "report"
    assemble(VIEWS, report)
    _generate(report)
    server = _serve(report)
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/run/{PASS_ID}/"
        script = (
            "import { openChrome } from "
            + json.dumps((ROOT / "tools/printable/cdp.mjs").as_uri())
            + ";"
            "const browser = await openChrome(process.argv[1], { timeoutMs: 30000 });"
            "const id = process.argv[2];"
            "try {"
            "  await browser.goto(process.argv[3]);"
            "  await browser.waitFor('document.documentElement.dataset.runReady === ' + JSON.stringify(id));"
            "  await new Promise((r) => setTimeout(r, 500));"
            "  const info = await browser.evaluate(`(() => ({"
            "    staticStillThere: !!document.querySelector('#run-detail article.run-static'),"
            "    loading: (document.getElementById('run-detail')?.innerText || '').includes('Loading '),"
            "    listItems: document.querySelectorAll('#runs-list li').length,"
            "    switchHidden: document.getElementById('run-switch')?.hidden ?? null,"
            "    replay: document.body.innerText.includes('example-lantern-replay'),"
            "    history: document.body.innerText.includes('Loading run history'),"
            "  }))()`);"
            "  process.stdout.write(JSON.stringify(info));"
            "} finally { await browser.close(); }"
        )
        done = subprocess.run(
            ["node", "--input-type=module", "-e", script, chrome, PASS_ID, url],
            capture_output=True,
            text=True,
            check=False,
            timeout=40,
        )
    finally:
        server.shutdown()
        server.server_close()
    assert done.returncode == 0, done.stderr
    info = json.loads(done.stdout)
    assert info["staticStillThere"] is True
    assert info["loading"] is False
    assert info["listItems"] == 0
    assert info["switchHidden"] is True
    assert info["replay"] is False
    assert info["history"] is False


def test_javascript_never_paints_the_static_index_list(tmp_path):
    # The list is in the raw HTML. With JavaScript it is hidden before the
    # first paint, so a sample of every frame does not see it.
    chrome = _chrome()
    report = tmp_path / "report"
    assemble(VIEWS, report)
    _generate(report)
    raw = (report / "index.html").read_text(encoding="utf-8")
    assert 'id="static-runs"' in raw
    assert PASS_ID in raw
    assert 'document.documentElement.classList.add("js")' in raw
    assert "html.js #static-runs{display:none !important}" in raw
    run_page = (report / "run" / PASS_ID / "index.html").read_text(encoding="utf-8")
    assert 'id="static-runs"' not in run_page
    server = _serve(report)
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        script = (
            "import { openChrome } from "
            + json.dumps((ROOT / "tools/printable/cdp.mjs").as_uri())
            + ";"
            "const browser = await openChrome(process.argv[1], { timeoutMs: 30000 });"
            "try {"
            "  await browser.page('Page.addScriptToEvaluateOnNewDocument', { source: `"
            "    window.__samples = [];"
            "    const tick = () => {"
            "      const el = document.getElementById('static-runs');"
            "      if (el) {"
            "        const style = getComputedStyle(el);"
            "        const rect = el.getBoundingClientRect();"
            "        window.__samples.push(style.display !== 'none' && rect.height > 0);"
            "      }"
            "      if ((window.__samples.length) < 30) requestAnimationFrame(tick);"
            "    };"
            "    requestAnimationFrame(tick);"
            "  ` });"
            "  await browser.goto(process.argv[2]);"
            "  await browser.waitFor(\"document.querySelectorAll('.history-row').length > 0\");"
            "  await new Promise((r) => setTimeout(r, 200));"
            "  const info = await browser.evaluate(`({"
            "    n: window.__samples.length,"
            "    visible: window.__samples.filter(Boolean).length,"
            "    article: !!document.querySelector('article.run-static'),"
            "  })`);"
            "  process.stdout.write(JSON.stringify(info));"
            "} finally { await browser.close(); }"
        )
        done = subprocess.run(
            ["node", "--input-type=module", "-e", script, chrome, url],
            capture_output=True,
            text=True,
            check=False,
            timeout=40,
        )
    finally:
        server.shutdown()
        server.server_close()
    assert done.returncode == 0, done.stderr
    info = json.loads(done.stdout)
    assert info["n"] > 0
    assert info["visible"] == 0
    assert info["article"] is False


def test_redirect_target_for_a_fragment_link():
    script = (
        "import { redirectTarget } from " + json.dumps(GENERATOR.as_uri()) + ";"
        "const ids = ['01a26a00-0000-7000-8000-000000000001'];"
        "const id = ids[0];"
        "console.log(JSON.stringify({"
        "  hash: redirectTarget('/lab/index.html', '', '#run=' + id, ids),"
        "  stay: redirectTarget('/lab/run/' + id + '/', '', '#run=' + id, ids),"
        "  capture: redirectTarget('/lab/index.html', '?print=1', '#run=' + id, ids),"
        "  unknown: redirectTarget('/lab/', '', '#run=01a26a00-0000-7000-8000-000000000099', ids),"
        "  only: redirectTarget('/lab/', '', '', ids),"
        "  many: redirectTarget('/lab/', '', '', ids.concat(['01a26a00-0000-7000-8000-000000000002'])),"
        "}));"
    )
    done = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    found = json.loads(done.stdout)
    assert found["hash"] == f"run/{PASS_ID}/"
    assert found["stay"] is None
    assert found["capture"] is None
    assert found["unknown"] is None
    assert found["only"] == f"run/{PASS_ID}/"
    assert found["many"] is None


def test_refuses_an_id_that_is_not_a_uuidv7(tmp_path):
    report = tmp_path / "report"
    assemble(VIEWS, report)
    index_path = report / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    index["runs"][0]["id"] = "../escape"
    index_path.write_text(json.dumps(index), encoding="utf-8")
    done = subprocess.run(
        ["node", str(GENERATOR), "--report", str(report)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 1
    assert "UUIDv7" in done.stderr
    assert not (report / "run").exists()
