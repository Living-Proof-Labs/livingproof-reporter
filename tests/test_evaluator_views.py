# SPDX-License-Identifier: Apache-2.0
"""Evaluator views: copied only from installed, registered evaluators, loaded in a
sandboxed frame, with the generic display when there is no view or it fails.

The reference view is Example Lantern Check (examples/example-lantern-check), a
made-up evaluator the dev setup installs in editable mode. These tests find it
through its real registration, not through a fixture shortcut.
"""

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from livingproof_reporter import views
from livingproof_reporter.assemble import AssembleError, assemble
from livingproof_reporter.server import ReporterConfigError, create_server

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "design" / "evaluator-views"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
PROBE = ROOT / "tests" / "views_probe.mjs"
LANTERN = "example-lantern-check"
AI_AGENT = "ai-agent"
ADVISORY = "01a26a00-0000-7000-8000-000000000007"
REPLAY = "01a26a00-0000-7000-8000-000000000004"
MEDIA = "01a26a00-0000-7000-8000-000000000005"

# Skips without node locally, but fails in CI (see conftest.require_node).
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


def _fake_view(tmp_path: Path, monkeypatch, name: str, files: dict[str, str]) -> Path:
    """Install a throwaway view package and make it the only registered view.

    The module gets a name of its own, so it never collides with the installed
    reference package.
    """
    package = tmp_path / "pkgs" / f"throwaway_view_{tmp_path.name.replace('-', '_')}"
    (package / "view").mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    for rel, text in files.items():
        (package / "view" / rel).write_text(text, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path / "pkgs"))
    module = package.name
    point = SimpleNamespace(
        name=name,
        load=lambda: __import__(module),
        dist=SimpleNamespace(name=name, version="0.0.1"),
    )
    monkeypatch.setattr(views, "_entry_points", lambda: [point])
    return package


def _page(body: str = "") -> str:
    return f"<!doctype html><html><head>{views.CSP_META}</head><body>{body}</body></html>"


def test_the_reference_view_is_found_through_its_installed_registration():
    found = views.registered_views()
    assert LANTERN in found
    view = found[LANTERN]
    assert view.package == "example-lantern-check"
    assert (view.root / "index.html").is_file()
    entry = (view.root / "index.html").read_text(encoding="utf-8")
    assert views.CSP_META in entry
    assert entry.index(views.CSP_META) < entry.index("<script")


def test_assemble_copies_the_registered_view_with_checksums(tmp_path):
    out = assemble(FIXTURE, tmp_path / "report")
    record = json.loads((out / "evaluators" / "views.json").read_text(encoding="utf-8"))
    assert record["format"] == "livingproof-evaluator-views/0"
    assert set(record["views"]) == {AI_AGENT, LANTERN}
    for evaluator, view in record["views"].items():
        assert view["entry"] == f"evaluators/{evaluator}/view/index.html"
        assert view["package"] == "example-lantern-check"
        assert sorted(view["files"]) == ["index.html", "view.css", "view.js"]
        for rel, digest in view["files"].items():
            data = (out / "evaluators" / evaluator / "view" / rel).read_bytes()
            assert hashlib.sha256(data).hexdigest() == digest
    # The results are copied as before, and a repeat assemble replaces the output.
    assert (out / "runs" / REPLAY / "run.json").is_file()
    assemble(FIXTURE, tmp_path / "report")


def test_a_registered_view_no_run_uses_is_not_copied(tmp_path):
    out = assemble(HISTORY, tmp_path / "report")
    assert not (out / "evaluators").exists()


def test_a_name_in_the_results_never_brings_in_a_view(tmp_path, monkeypatch):
    # Nothing is registered: the lantern id stored in the runs copies nothing,
    # even though the results name it.
    monkeypatch.setattr(views, "_entry_points", list)
    out = assemble(FIXTURE, tmp_path / "report")
    assert not (out / "evaluators").exists()


def test_a_view_without_the_policy_is_refused(tmp_path, monkeypatch):
    _fake_view(
        tmp_path,
        monkeypatch,
        LANTERN,
        {"index.html": "<!doctype html><script src='x.js'></script>", "x.js": ""},
    )
    with pytest.raises(AssembleError) as caught:
        assemble(FIXTURE, tmp_path / "report")
    assert "Content-Security-Policy" in str(caught.value)
    assert not (tmp_path / "report").exists()


def test_a_policy_after_the_first_script_is_refused(tmp_path, monkeypatch):
    late = f"<!doctype html><head><script src='x.js'></script>{views.CSP_META}</head>"
    _fake_view(tmp_path, monkeypatch, LANTERN, {"index.html": late, "x.js": ""})
    with pytest.raises(AssembleError):
        assemble(FIXTURE, tmp_path / "report")


def test_every_page_in_a_view_needs_the_policy(tmp_path, monkeypatch):
    # Any page in view/ is served at the report's own origin, so a second page
    # without the policy element would run there with no limits.
    _fake_view(
        tmp_path, monkeypatch, LANTERN, {"index.html": _page(), "escape.html": "<script>1</script>"}
    )
    with pytest.raises(AssembleError):
        assemble(FIXTURE, tmp_path / "report")
    with pytest.raises(ReporterConfigError):
        create_server(FIXTURE, host="127.0.0.1", port=0)


def test_another_page_with_the_policy_is_accepted(tmp_path, monkeypatch):
    _fake_view(
        tmp_path, monkeypatch, LANTERN, {"index.html": _page(), "more.HTM": _page("<p>x</p>")}
    )
    out = assemble(FIXTURE, tmp_path / "report")
    assert (out / "evaluators" / LANTERN / "view" / "more.HTM").is_file()


@pytest.mark.parametrize("name", ["logo.svg", "LOGO.SVG", "page.xhtml", "data.xml", "style.xsl"])
def test_documents_that_cannot_carry_the_policy_are_refused(tmp_path, monkeypatch, name):
    _fake_view(tmp_path, monkeypatch, LANTERN, {"index.html": _page(), name: "<svg onload='1'/>"})
    with pytest.raises(AssembleError):
        assemble(FIXTURE, tmp_path / "report")


def test_a_view_with_a_symlink_is_refused(tmp_path, monkeypatch):
    package = _fake_view(tmp_path, monkeypatch, LANTERN, {"index.html": _page()})
    secret = tmp_path / "secret.txt"
    secret.write_text("not part of any view", encoding="utf-8")
    (package / "view" / "leak.txt").symlink_to(secret)
    with pytest.raises(AssembleError) as caught:
        assemble(FIXTURE, tmp_path / "report")
    assert "symlink" in str(caught.value)


def test_ids_that_are_not_plain_names_are_skipped(monkeypatch):
    bad = SimpleNamespace(name="../escape", load=lambda: sys, dist=None)
    monkeypatch.setattr(views, "_entry_points", lambda: [bad])
    assert views.registered_views() == {}


def test_dotfiles_and_python_files_stay_out_of_the_copy(tmp_path, monkeypatch):
    _fake_view(
        tmp_path,
        monkeypatch,
        LANTERN,
        {"index.html": _page(), ".hidden": "x", "tool.py": "x", "a.css": ""},
    )
    out = assemble(FIXTURE, tmp_path / "report")
    copied = sorted(p.name for p in (out / "evaluators" / LANTERN / "view").iterdir())
    assert copied == ["a.css", "index.html"]


# --- serve loads views the same way ---------------------------------------


def _get(base: str, path: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(base + path) as reply:
            return reply.status, reply.read()
    except urllib.error.HTTPError as error:
        return error.code, b""


def test_serve_answers_the_same_view_files_as_assemble_without_a_copy(tmp_path):
    out = assemble(FIXTURE, tmp_path / "report")
    server, base = _serve(FIXTURE)
    try:
        assert not (FIXTURE / "evaluators").exists()
        status, listing = _get(base, "evaluators/views.json")
        assert status == 200
        assert listing == (out / "evaluators" / "views.json").read_bytes()
        for rel in json.loads(listing)["views"][LANTERN]["files"]:
            status, body = _get(base, f"evaluators/{LANTERN}/view/{rel}")
            assert status == 200
            assert body == (out / "evaluators" / LANTERN / "view" / rel).read_bytes()
    finally:
        server.shutdown()
        server.server_close()


def test_serve_never_serves_a_view_from_the_results_folder(tmp_path, monkeypatch):
    results = tmp_path / "results"
    shutil.copytree(FIXTURE, results)
    # A results folder that carries its own views.json and view files.
    planted = results / "evaluators" / "planted" / "view"
    planted.mkdir(parents=True)
    (planted / "index.html").write_text("<script>alert(1)</script>", encoding="utf-8")
    (results / "evaluators" / "views.json").write_text("{}", encoding="utf-8")
    (results / "evaluators" / LANTERN / "view").mkdir(parents=True)
    (results / "evaluators" / LANTERN / "view" / "index.html").write_text("x", encoding="utf-8")
    monkeypatch.setattr(views, "_entry_points", list)
    server, base = _serve(results)
    try:
        for path in (
            "evaluators/views.json",
            "evaluators/planted/view/index.html",
            f"evaluators/{LANTERN}/view/index.html",
        ):
            assert _get(base, path)[0] == 404, path
        # Everything else in the results folder is served as before.
        assert _get(base, "index.json")[0] == 200
        assert _get(base, f"runs/{REPLAY}/evaluators/{LANTERN}/result.json")[0] == 200
    finally:
        server.shutdown()
        server.server_close()


def test_serve_gives_the_installed_view_over_one_in_the_results_folder(tmp_path):
    results = tmp_path / "results"
    shutil.copytree(FIXTURE, results)
    (results / "evaluators" / LANTERN / "view").mkdir(parents=True)
    (results / "evaluators" / LANTERN / "view" / "index.html").write_text(
        "planted", encoding="utf-8"
    )
    server, base = _serve(results)
    try:
        status, body = _get(base, f"evaluators/{LANTERN}/view/index.html")
        assert status == 200
        assert views.CSP_META.encode() in body
        assert b"planted" not in body
    finally:
        server.shutdown()
        server.server_close()


# --- In a browser -----------------------------------------------------------


def _serve(results: Path):
    server = create_server(results, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


@pytest.fixture(scope="module")
def shown(tmp_path_factory) -> dict:
    chrome = _chrome()
    tmp = tmp_path_factory.mktemp("views")
    with_views = assemble(FIXTURE, tmp / "report")
    # serve answers views from installed packages, so each server is started
    # with the registration it should see: the reference view, none, and a view
    # whose script is missing, so it never reports back.
    # One run only: the report keeps the open view when the address changes.
    one = tmp / "one-run"
    shutil.copytree(FIXTURE, one)
    index = json.loads((one / "index.json").read_text(encoding="utf-8"))
    index["runs"] = [run for run in index["runs"] if run["id"] == REPLAY]
    (one / "index.json").write_text(json.dumps(index), encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        servers = [_serve(with_views)]
        patch.setattr(views, "_entry_points", list)
        servers.append(_serve(FIXTURE))
    with pytest.MonkeyPatch.context() as patch:
        _fake_view(tmp, patch, LANTERN, {"index.html": _page('<script src="gone.js"></script>')})
        servers.append(_serve(FIXTURE))
    servers.append(_serve(one))
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    probe = None
    try:
        payload = {
            "chrome": chrome,
            "profile": profile,
            "views": servers[0][1],
            "plain": servers[1][1],
            "broken": servers[2][1],
            "advisory": ADVISORY,
            "single": servers[3][1],
            "replay": REPLAY,
            "media": MEDIA,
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
            pytest.fail("the evaluator-view probe timed out")
    finally:
        if probe is not None:
            try:
                os.killpg(probe.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            probe.wait()
        for server, _ in servers:
            server.shutdown()
            server.server_close()
        shutil.rmtree(profile, ignore_errors=True)
    assert probe.returncode == 0, stderr
    return json.loads(stdout)


def test_the_view_loads_in_a_sandboxed_frame(shown):
    replay = shown["replay"]
    assert replay["readyInTime"]
    frame = replay["opened"]["frame"]
    assert frame["sandbox"] == "allow-scripts"
    tokens = set(frame["sandbox"].split())
    assert not tokens & {
        "allow-same-origin",
        "allow-top-navigation",
        "allow-top-navigation-by-user-activation",
        "allow-forms",
        "allow-modals",
    }
    assert frame["src"] == f"evaluators/{LANTERN}/view/index.html"
    assert frame["title"] == "Example Lantern Check view"
    assert frame["height"] > 200
    assert abs(frame["width"] - frame["panelWidth"]) < 40
    inside = replay["frame"]
    assert inside["origin"] == "null"
    assert inside["parentReachable"] is False
    assert inside["csp"] == views.CSP


def test_ai_agent_links_run_and_copies_antigravity_prompt(shown):
    panel = shown["aiAgent"]
    assert "mcp evaluator" in panel["indexLabel"].lower()
    assert panel["ready"] is True
    assert panel["sandbox"] == "allow-scripts"
    assert panel["entry"] == "evaluators/ai-agent/view/index.html"
    assert panel["content"]["title"] == "Evaluate with an AI assistant"
    assert "Starting a conversation does not submit an evaluation." in panel["content"]["text"]
    assert (
        "The Gemini web app is not supported for submitting evaluations."
        in panel["content"]["text"]
    )
    assert panel["localPage"].startswith("http://127.0.0.1:")
    local_prompt = f"Help me evaluate this robot run: {panel['localPage']}"
    assert panel["localLink"]["links"]["chatgpt"]["prompt"] == local_prompt
    assert panel["localLink"]["links"]["claude"]["prompt"] == local_prompt
    assert panel["localLink"]["links"]["grok"]["prompt"] == local_prompt
    assert "cannot open its link" in panel["localNote"]
    assert panel["privateChoices"] == {
        "visible": True,
        "copyVisible": False,
        "choices": [
            ["Evaluate with ChatGPT", "true", False],
            ["Evaluate with Claude", "true", False],
            ["Evaluate with Grok", "true", False],
            ["Open Antigravity Remote", "true", False],
        ],
    }
    prompt = (
        "Help me evaluate this robot run: "
        f"https://docs.livingprooflabs.com/livingproof-reporter/gallery/evaluator-views/#run={ADVISORY}"
    )
    print_prompt = prompt.replace(f"#run={ADVISORY}", f"print/{ADVISORY}/")
    assert panel["printableLink"]["copyPrompt"] == print_prompt
    assert panel["copyStatus"] == "Copied. Paste it into Antigravity Remote."
    assert panel["clipboard"] == print_prompt
    for provider in ("chatgpt", "claude", "grok"):
        assert panel["printableLink"]["links"][provider]["prompt"] == print_prompt
    for provider in ("chatgpt", "claude", "grok"):
        assert panel["otherRunLink"]["links"][provider]["prompt"] == prompt.replace(
            ADVISORY, "01a26a00-0000-7000-8000-000000000004"
        )
    links = panel["publicLink"]["links"]
    assert set(links) == {"chatgpt", "claude", "grok", "antigravity"}
    assert panel["localLink"]["copyPrompt"] == local_prompt
    assert panel["otherRunLink"]["copyPrompt"] == prompt.replace(
        ADVISORY, "01a26a00-0000-7000-8000-000000000004"
    )
    assert links["antigravity"] == {
        "origin": "https://antigravity.google.com",
        "path": "/remote/",
        "prompt": None,
        "search": "",
        "target": "_blank",
        "rel": "noopener noreferrer",
    }
    for provider, origin, path in (
        ("chatgpt", "https://chatgpt.com", "/"),
        ("claude", "https://claude.ai", "/new"),
        ("grok", "https://grok.com", "/"),
    ):
        link = links[provider]
        assert (link["origin"], link["path"]) == (origin, path)
        assert link["target"] == "_blank"
        assert link["rel"] == "noopener noreferrer"
        assert link["prompt"] == prompt
    assert panel["unsetChoices"] == panel["privateChoices"]
    assert panel["guide"]["status"] == 200
    relative = "evaluators/ai-agent/output/review-instructions-v3.md"
    assert panel["guide"]["path"].endswith(f"/runs/{ADVISORY}/{relative}")
    guide = (FIXTURE / "review-instructions-v3.md").read_bytes()
    assert panel["guide"]["text"].encode() == guide
    assert b"review_bundle" in guide
    assert b"**Draft only. Nothing sent.**" in guide
    assert b"**Approve and send this draft**" in guide
    assert b"**Improve the draft**" in guide
    assert b"Submit this exact evaluation?" not in guide
    assert ADVISORY.encode() in guide
    run = json.loads((FIXTURE / "runs" / ADVISORY / "run.json").read_text(encoding="utf-8"))
    artifact = next(item for item in run["artifacts"] if item["path"] == relative)
    assert artifact["evaluator"] == AI_AGENT
    assert artifact["sha256"] == hashlib.sha256(guide).hexdigest()


def test_a_view_cannot_open_a_tab_or_reach_the_report_from_one(shown):
    # The escape from the review of the first version: the view opens its own page
    # (same origin as the report once out of the sandbox) and reaches the report
    # through the popup's opener. The frame cannot open tabs at all now.
    escape = shown["replay"]["popup"]["escape"]
    assert escape["opened"] is False
    assert escape["newPages"] == 0
    assert escape["top"] == "SecurityError"
    assert escape["parentDocument"] == "SecurityError"
    assert escape["textChanged"] is False
    assert escape["urlChanged"] is False


def test_a_click_on_the_views_link_opens_the_tab_through_the_report(shown):
    popup = shown["replay"]["popup"]
    click = popup["click"]
    # A real click inside the frame reaches the report as user activation, so
    # the report opens the tab itself: no fallback button.
    assert click["pages"] == [click["expected"]]
    assert click["facts"]["noOpener"] is True
    assert click["button"] is None
    assert popup["external"]["newPages"] == 1


def test_the_report_opens_only_addresses_it_allows(shown):
    popup = shown["replay"]["popup"]
    assert [item["newPages"] for item in popup["refused"]] == [0] * len(popup["refused"])
    assert len(popup["refused"]) == 9
    # With no fresh click the report shows its own button instead of opening.
    without = popup["withoutClick"]
    assert without["newPages"] == 0
    assert without["button"]["href"] == "https://example.com/review?x=1"
    assert without["button"]["target"] == "_blank"
    assert set(without["button"]["rel"].split()) == {"noopener", "noreferrer"}
    # Refused addresses leave that button as it was.
    assert popup["buttonAfterRefused"] == without["button"]


def test_which_addresses_a_view_may_have_opened():
    page = {"origin": "https://reports.example", "pathname": "/lab/", "search": ""}
    cases = [
        "https://chatgpt.com/?q=hello",
        "https://reports.example/lab/#run=abc",
        "https://reports.example/lab/evaluators/x/view/index.html",
        "https://reports.example/lab/index.json",
        "http://example.com/",
        "http://localhost:8000/x",
        "http://127.0.0.1:8000/x",
        "javascript:alert(1)",
        "https://u:p@example.com/",
        "/relative",
        "",
        7,
    ]
    got = _helpers({"opens": cases, "page": page})["opens"]
    assert got == [
        "https://chatgpt.com/?q=hello",
        "https://reports.example/lab/#run=abc",
        None,
        None,
        None,
        "http://localhost:8000/x",
        "http://127.0.0.1:8000/x",
        None,
        None,
        None,
        None,
        None,
    ]


def test_the_view_gets_its_data_and_replays_it_with_a_slider(shown):
    inside = shown["replay"]["frame"]
    assert inside["title"] == "Example Lantern Check"
    assert inside["events"] == 7
    assert inside["sliderMax"] == "6"
    assert "Start at the gate" in inside["first"]
    assert "Cross the courtyard" in inside["moved"]
    assert inside["current"].endswith("Cross the courtyard")


# How far the frame may differ from the view's content, in CSS pixels.
FIT = 4


def _fits(size: dict) -> None:
    assert size["frame"] is not None
    assert abs(size["frame"] - size["content"]) <= FIT, size
    assert size["scrolls"] is False, size


def test_the_frame_fits_the_view_content_and_shrinks_as_well_as_grows(shown):
    sizes = shown["replay"]["sizes"]
    for name in ("opened", "grown", "shrunk", "narrow", "wideAgain"):
        _fits(sizes[name])
    assert sizes["grown"]["frame"] - sizes["opened"]["frame"] >= 600 - FIT
    assert abs(sizes["shrunk"]["frame"] - sizes["opened"]["frame"]) <= FIT
    # A narrower page wraps the content taller; widening it again shrinks it back.
    assert sizes["narrow"]["frame"] != sizes["opened"]["frame"]
    assert abs(sizes["wideAgain"]["frame"] - sizes["opened"]["frame"]) <= FIT
    # The media view grows once its images load.
    _fits(shown["media"]["sizes"])
    assert shown["media"]["sizes"]["frame"] > 400


def test_the_view_reads_only_the_files_listed_for_it(shown):
    inside = shown["replay"]["frame"]
    assert inside["refused"] == {"ok": False, "length": 0}
    assert inside["otherRun"]["ok"] is False
    assert inside["allowed"]["ok"] is True
    assert inside["allowed"]["length"] > 100


def test_the_view_follows_the_page_theme(shown):
    replay = shown["replay"]
    assert replay["frame"]["scheme"] == "light"
    assert replay["frame"]["surface"] == replay["parentSurface"]
    assert replay["dark"]["scheme"] == "dark"
    assert replay["dark"]["surface"] == replay["darkParentSurface"]
    assert replay["dark"]["surface"] != replay["parentSurface"]
    # The frame shares the page's dark scheme, so the panel shows through it.
    assert replay["darkFrameScheme"] == "dark"


def test_the_stored_fields_stay_in_the_page_beside_a_view(shown):
    replay = shown["replay"]
    for state in (replay["closed"], replay["opened"]):
        assert state["state"] == "ready"
        assert state["fieldsOpen"] is False
        assert state["fieldsCard"] is True
        assert state["genericText"] > 100
    # Example Path Check ships no view: its panel is the generic display.
    assert replay["opened"]["otherFrame"] is False
    assert replay["opened"]["otherCard"] is True


def test_the_media_view_shows_images_and_a_clip_from_output_files(shown):
    inside = shown["media"]["frame"]
    assert inside["images"] == 3
    assert inside["loaded"] == 3
    assert inside["video"]["readyState"] >= 1
    assert abs(inside["video"]["duration"] - 3) < 0.5
    assert "/evaluators/example-lantern-check/output/clip.webm" in inside["video"]["src"]
    assert all("Made-up" in caption for caption in inside["captions"])
    outputs = shown["media"]["opened"]["genericOutputs"]
    assert len(outputs) == 3
    assert all(item["alt"] and item["description"] for item in outputs)


def test_without_views_the_generic_display_shows(shown):
    plain = shown["plain"]
    assert plain["frame"] is None
    assert plain["state"] is None
    assert plain["fieldsOpen"] is None
    assert plain["genericCard"] is True
    assert plain["genericText"] > 100


def test_a_view_that_never_starts_falls_back_to_the_generic_display(shown):
    broken = shown["broken"]
    assert broken["early"]["state"] == "loading"
    assert broken["early"]["fieldsOpen"] is True
    assert broken["fellBack"]
    after = broken["after"]
    assert after["state"] == "fallback"
    assert after["frame"] is None
    assert after["fieldsOpen"] is True
    assert after["genericText"] > 100
    assert after["note"].startswith("The evaluator\u2019s own view did not load")


def test_no_sideways_scroll_at_390_with_a_view_open(shown):
    narrow = shown["replay"]["narrow"]
    assert narrow["innerWidth"] == 390
    assert narrow["scrollWidth"] <= 390
    assert narrow["frame"]["width"] <= 390


def _helpers(payload: dict) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(ROOT / "tests" / "view_helpers_probe.mjs")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_frame_address_comes_from_the_id_not_a_stored_path():
    listed = {LANTERN: {"entry": "https://elsewhere.example/x.html"}, "../up": {}}
    entries = _helpers({"views": listed, "ids": [LANTERN, "missing", "../up", 7]})["entries"]
    assert entries == [f"evaluators/{LANTERN}/view/index.html", None, None, None]
    assert _helpers({"views": None, "ids": [LANTERN]})["entries"] == [None]


def test_a_view_may_read_its_own_files_and_its_inputs_only():
    artifacts = [
        {
            "path": "a/result.json",
            "producer": LANTERN,
            "role": "evaluator-result",
            "sha256": "1",
            "title": "Result document",
            "description": "Plain text summary of result.",
        },
        {"path": "a/output/x.png", "producer": LANTERN, "role": "evaluator-output"},
        {
            "path": "m/manifest.json",
            "producer": "verifier",
            "role": "evidence-manifest",
            "sha256": "2",
        },
        {"path": "b/other.json", "producer": "example-path-check", "sha256": "3"},
        {
            "path": "o/observations.mcap",
            "producer": "verifier",
            "role": "observation",
            "sha256": "4",
        },
    ]
    files = _helpers(
        {
            "artifacts": artifacts,
            "evaluator": LANTERN,
            "inputs": [{"sha256": "2"}, {"sha256": None}],
        }
    )["files"]
    assert [item["path"] for item in files] == [
        "a/result.json",
        "a/output/x.png",
        "m/manifest.json",
    ]
    assert files[0]["url"] == "u:a/result.json"
    assert files[0]["title"] == "Result document"
    assert files[0]["description"] == "Plain text summary of result."
    assert files[1]["title"] is None
    assert files[1]["description"] is None


def test_frame_heights_are_clamped_and_messages_need_the_protocol():
    result = _helpers(
        {
            "heights": [10, 500.2, 99999, "300", None],
            "messages": [
                {"protocol": "livingproof-view/1", "type": "ready"},
                {"protocol": "other", "type": "ready"},
                {"type": "ready"},
                "ready",
                None,
            ],
        }
    )
    assert result["heights"] == [80, 501, 4000, None, None]
    assert result["messages"] == [True, False, False, False, False]


def test_the_view_is_told_the_address_of_the_page(shown):
    seen = shown["replay"]["pageUrl"]
    assert seen["expected"].startswith("http://127.0.0.1:")
    assert "#run=" in seen["expected"]
    assert seen["seen"]["href"] == seen["expected"]
    assert seen["seen"]["text"].endswith(seen["expected"])


def test_the_view_hears_when_the_address_changes_and_opens_it_in_a_new_tab(shown):
    single = shown["single"]
    assert single["sameFrame"] == 1
    assert single["before"]["seen"]["href"] == single["before"]["expected"]
    assert single["after"]["expected"].endswith("&moved=1")
    assert single["after"]["seen"]["href"] == single["after"]["expected"]


def test_the_page_address_is_given_only_for_web_addresses_without_credentials():
    pages = [
        "https://reports.example/run/#run=abc",
        "http://user:secret@127.0.0.1:8000/index.html?x=1#run=abc",
        "file:///home/x/report/index.html#run=abc",
        "about:blank",
        "not a url",
    ]
    got = _helpers({"pages": pages})["pages"]
    assert got == [
        "https://reports.example/run/#run=abc",
        "http://127.0.0.1:8000/index.html?x=1#run=abc",
        None,
        None,
        None,
    ]
