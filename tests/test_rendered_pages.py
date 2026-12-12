# SPDX-License-Identifier: Apache-2.0
"""The history, compare, and run pages render in a real browser from the assembled fixture."""

import hashlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from livingproof_reporter.server import create_server

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "rendered_probe.mjs"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
TWENTY = "unitree-g1-stock-mujoco-out-and-back-20"
# The out-and-back-20 run that gets a 12.0.0-shaped trial record in the copy.
RUN_ID = "01a257b4-5208-7ea2-9d26-934b484e73cf"
# Not the trial file the example stores, so it is not in the run's files.
TRIAL_PATH = f"trials/{TWENTY}/trial-not-listed.json"
# The run that stores the sample screencast, and the lone run, which the copy
# gives a video but no trial record.
VIDEO_ID = "01a261fe-6640-7237-8288-1584d8c4fa28"
VIDEO_NAME = f"{TWENTY}.webm"
VIDEO_PATH = f"trials/{TWENTY}/video/{VIDEO_NAME}"
# A stopped hallway run: its one evaluator stored INCONCLUSIVE and no findings,
# and the copy leaves its files unchanged.
QUIET_ID = "01a2644a-bb88-7c1c-8997-24caf4941d40"
LONE_NAME = "example-lone-trial"
_LONE: list[str] = []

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


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _results_with_a_trial_record(dest: Path) -> Path:
    """Copy the history example and give one run a verifier 12.0.0 trial record.

    The record stores name, path, and outcome but no sha256, and the trial file
    is not in the run's files: the card should show "Not stored" and the path as
    plain text. The other 23 runs are unchanged, so the report stays multi-run.
    """
    results = dest / "history-example"
    shutil.copytree(HISTORY, results)
    run_dir = results / "runs" / RUN_ID
    manifest_rel = f"trials/{TWENTY}/evidence-manifest/manifest.json"
    manifest = run_dir / manifest_rel
    record = json.loads(manifest.read_text(encoding="utf-8"))
    record["trial"] = {"name": TWENTY, "path": TRIAL_PATH, "outcome": "time_limit"}
    manifest.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    run_json = run_dir / "run.json"
    run = json.loads(run_json.read_text(encoding="utf-8"))
    for artifact in run["artifacts"]:
        if artifact["path"] == manifest_rel:
            artifact["sha256"] = _sha256(manifest)
    run_json.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    lone = _give_one_run_a_name_of_its_own(results)
    _give_a_run_a_video_without_a_trial_record(results, lone)
    return results


def _give_a_run_a_video_without_a_trial_record(results: Path, run_id: str) -> None:
    """Store the sample screencast on a run whose manifest has no `trial` record.

    The run then has no Run details card of its own, so the page makes one to
    hold the player.
    """
    run_dir = results / "runs" / run_id
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    manifest_rel = next(a["path"] for a in run["artifacts"] if a["role"] == "evidence-manifest")
    manifest = run_dir / manifest_rel
    record = json.loads(manifest.read_text(encoding="utf-8"))
    del record["trial"]
    manifest.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    sample = HISTORY / "runs" / VIDEO_ID / VIDEO_PATH
    path = f"trials/{run['trial']['name']}/video/{VIDEO_NAME}"
    (run_dir / path).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(sample, run_dir / path)
    for artifact in run["artifacts"]:
        if artifact["path"] == manifest_rel:
            artifact["sha256"] = _sha256(manifest)
    run["artifacts"].append(
        {
            "id": path,
            "role": "video",
            "trial": run["trial"]["name"],
            "path": path,
            "sha256": _sha256(run_dir / path),
            "media_type": "video/webm",
        }
    )
    (run_dir / "run.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")


def _give_one_run_a_name_of_its_own(results: Path) -> str:
    """Rename the trial of one hallway run so no other run shares its name.

    Only the stored name changes, in index.json and in that run's run.json. The
    run's files keep their paths. The report stays multi-run, and that run has
    no other runs of its trial name.
    """
    index_json = results / "index.json"
    index = json.loads(index_json.read_text(encoding="utf-8"))
    entry = next(
        item for item in index["runs"] if item["trial"]["name"] == "unitree-g1-stock-mujoco-hallway"
    )
    entry["trial"]["name"] = LONE_NAME
    index_json.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    run_json = results / entry["manifest"]
    run = json.loads(run_json.read_text(encoding="utf-8"))
    run["trial"]["name"] = LONE_NAME
    run_json.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    _LONE.append(entry["id"])
    return entry["id"]


def _stop_group(probe: subprocess.Popen) -> None:
    # The probe leads its own process group, so Chrome goes with it even when
    # the probe was killed or timed out before its own cleanup ran.
    try:
        os.killpg(probe.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    probe.wait()


@pytest.fixture(scope="module")
def rendered(tmp_path_factory) -> dict:
    chrome = _chrome()
    results = _results_with_a_trial_record(tmp_path_factory.mktemp("rendered"))
    server = create_server(results, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # The probe removes this folder itself; the finally below covers a probe
    # that was killed before it could.
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    probe = None
    try:
        payload = {
            "chrome": chrome,
            "profile": profile,
            "base": f"http://127.0.0.1:{server.server_address[1]}/",
            "trial": TWENTY,
            "filter": "out-and-back-20",
            "run": RUN_ID,
            "lone": _LONE[-1],
            "quiet": QUIET_ID,
            "video": VIDEO_ID,
            "videoOnly": _LONE[-1],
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
            pytest.fail("the rendered-page probe timed out")
    finally:
        if probe is not None:
            _stop_group(probe)
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile, ignore_errors=True)
    assert probe.returncode == 0, stderr
    return json.loads(stdout)


def test_history_page_renders_every_run_with_its_breadcrumb(rendered):
    history = rendered["history"]
    assert history["title"] == "Run history"
    assert history["crumbs"][-1] == {"text": "Run history", "href": None, "current": "page"}
    assert history["rows"] == 24
    assert history["count"] == "24 runs"
    # The three example trial names, and the one renamed to stand alone.
    assert len(history["names"]) == 4
    assert f"#compare={TWENTY}" in history["names"]


def test_find_a_run_narrows_the_rendered_list(rendered):
    filtered = rendered["filtered"]
    assert filtered["rows"] == 10
    assert filtered["count"] == "10 runs"
    assert filtered["trials"] == [TWENTY]


def test_compare_route_renders_the_compare_view(rendered):
    compare = rendered["compare"]
    assert compare["title"] == "Compare runs"
    texts = [crumb["text"] for crumb in compare["crumbs"]]
    assert texts[-2:] == ["Run history", "Compare"]
    assert compare["crumbs"][-2]["href"] == "#history"
    assert compare["crumbs"][-1]["current"] == "page"
    assert compare["name"] == TWENTY
    assert compare["rows"] == 10
    assert compare["failedRows"] == 6
    assert compare["passRate"] == "40%"
    assert compare["runSort"] == "descending"


def test_scroll_region_is_named_and_marks_sit_under_their_headings(rendered):
    compare = rendered["compare"]
    assert compare["regionRole"] == "region"
    assert compare["regionFocusable"]
    assert compare["regionLabel"]
    assert compare["viewport"] == 1280
    assert compare["markOffset"] < 2


def test_headings_sort_the_rendered_table(rendered):
    sorted_view = rendered["sorted"]
    assert sorted_view["findingsSort"] == "descending"
    assert sorted_view["runSort"] is None
    counts = [int(cell) for cell in sorted_view["findings"]]
    assert counts == sorted(counts, reverse=True)


def test_breadcrumb_route_returns_to_history(rendered):
    assert rendered["back"] == {"title": "Run history", "rows": 24}


def test_run_details_card_sits_right_after_summary(rendered):
    card = rendered["run"]["card"]
    assert card["found"], card["order"]
    order = card["order"]
    assert order[order.index("Summary") + 1] == "Run details"
    assert order.index("Run details") < order.index("Provenance")
    assert order[-1] == "Provenance"
    assert list(card["rows"]) == ["Name", "Outcome", "Trial file", "Digest (SHA-256)"]
    assert {row["scope"] for row in card["rows"].values()} == {"row"}


def test_run_details_name_carries_the_repeat_suffix_as_a_pill(rendered):
    card = rendered["run"]["card"]
    assert card["rows"]["Name"]["text"] == TWENTY
    assert card["pill"] == "-20"
    assert card["pillInName"]
    assert "Repeat suffix" not in json.dumps(card)


def test_run_details_outcome_is_a_neutral_chip(rendered):
    chip = rendered["run"]["card"]["chip"]
    assert chip["text"] == "time_limit"
    # No verdict badge class and no verdict colour: the chip uses the table's text colour.
    assert sorted(chip["classes"]) == ["stored-id", "trial-outcome"]
    assert chip["color"] == rendered["run"]["card"]["cellColor"]


def test_run_details_says_not_stored_for_a_missing_key(rendered):
    digest = rendered["run"]["card"]["rows"]["Digest (SHA-256)"]
    assert digest["text"] == "Not stored"
    assert digest["missing"]


def test_run_details_shows_an_unlisted_trial_file_as_plain_text(rendered):
    row = rendered["run"]["card"]["rows"]["Trial file"]
    assert row["text"].startswith(TRIAL_PATH)
    assert row["links"] == 0


def test_evidence_note_scrolls_in_place_without_changing_the_route(rendered):
    run = rendered["run"]
    assert run["card"]["noteHref"] == "#evidence"
    before, after = run["before"], run["after"]
    assert before["hash"] == f"#run={RUN_ID}"
    assert after["hash"] == before["hash"]
    assert after["hashChanges"] == 0
    assert after["title"] == before["title"]
    assert after["title"] != "Run history"
    assert after["historyRows"] == 0
    assert after["runDetails"]
    assert after["scrollY"] > before["scrollY"]
    assert -2 <= after["evidenceTop"] <= 2
    assert after["focusIsEvidenceHeading"]


def test_run_page_sections_come_in_the_planned_order(rendered):
    order = rendered["run"]["card"]["order"]
    assert order == [
        "Summary",
        "Run details",
        "Similar runs",
        "Evidence",
        "Files",
        "Full lossless report",
        "Provenance",
    ]


def test_summary_holds_the_evaluator_row_and_the_stored_verdict(rendered):
    run = rendered["run"]
    assert run["atRest"]["inSummary"] == "Summary"
    assert run["texts"]["runTitle"] == TWENTY
    assert run["texts"]["summaryVerdict"] == "FAIL"
    assert run["atRest"]["listRole"] == "tablist"


def test_the_reporter_adds_no_verdict_lines_of_its_own(rendered):
    texts = rendered["run"]["texts"]
    assert texts["satisfied"] is False
    assert texts["noProblems"] is False
    assert texts["callouts"] == 0


def test_the_full_report_and_provenance_are_collapsed_but_still_in_the_page(rendered):
    cards = {item["title"]: item for item in rendered["run"]["texts"]["provenanceOpen"]}
    assert cards["Full lossless report"]["open"] is False
    assert cards["Provenance"]["open"] is False
    assert cards["Provenance"]["textLength"] > 100
    assert cards["Full lossless report"]["textLength"] > 1000
    assert rendered["run"]["texts"]["provenanceRows"][:2] == ["Run ID", "Format"]


def test_every_evaluator_panel_is_collapsed_at_rest_but_in_the_page(rendered):
    rest = rendered["run"]["atRest"]
    assert rest["count"] == 3
    assert rest["selected"] == ["false"] * 3
    assert rest["open"] == [False] * 3
    assert rest["hidden"] == [True] * 3
    assert rest["shown"] == [False] * 3
    assert all(length > 100 for length in rest["panelTextLengths"])
    assert rest["groups"] == ["run-evaluators"]
    assert all(line for line in rest["markLines"])


def test_the_marks_are_tabs_wired_to_their_panels(rendered):
    rest = rendered["run"]["atRest"]
    assert rest["roles"] == ["tab"] * 3
    assert rest["panelRoles"] == ["tabpanel"] * 3
    assert rest["controls"] == rest["panelIds"]
    assert rest["labelledby"] == rest["markIds"]
    assert sorted(rest["tabindex"]) == [-1, -1, 0]
    assert all(", " in name for name in rest["names"])
    assert rest["names"][0].endswith(", FAIL")


def test_opening_one_evaluator_closes_the_others(rendered):
    run = rendered["run"]
    first = run["openedFirst"]
    assert first["open"] == [True, False, False]
    assert first["selected"] == ["true", "false", "false"]
    assert first["shown"] == [True, False, False]
    second = run["openedSecond"]
    assert second["open"] == [False, True, False]
    assert second["selected"] == ["false", "true", "false"]
    assert second["shown"] == [False, True, False]
    assert second["hidden"] == [True, False, True]
    closed = run["closedAgain"]
    assert closed["open"] == [False] * 3
    assert closed["shown"] == [False] * 3


def test_the_open_panel_runs_the_full_width_below_the_row(rendered):
    opened = rendered["run"]["openedFirst"]
    panel, row, card = opened["panelBox"], opened["rowBox"], opened["cardBox"]
    assert panel["top"] >= row["bottom"]
    assert panel["width"] >= row["width"] - 1
    assert panel["width"] > card["width"] * 0.85
    assert panel["left"] >= card["left"]
    assert panel["right"] <= card["right"]


def test_the_evaluator_marks_work_from_the_keyboard(rendered):
    keyboard = rendered["run"]["keyboard"]
    assert keyboard["start"]["focus"] == 0
    assert keyboard["right"]["focus"] == 1
    assert keyboard["end"]["focus"] == 2
    assert keyboard["wrap"]["focus"] == 0
    assert keyboard["leftWrap"]["focus"] == 2
    assert keyboard["home"]["focus"] == 0
    # Moving focus does not open anything.
    for step in ("right", "end", "wrap", "leftWrap", "home"):
        assert keyboard[step]["open"] == [False] * 3, step
    # Only the focused mark is in the Tab order.
    assert keyboard["end"]["tabindex"] == [-1, -1, 0]
    assert keyboard["home"]["tabindex"] == [0, -1, -1]
    # Enter opens the focused mark, and the arrow keys then leave it open.
    assert keyboard["enter"]["open"] == [True, False, False]
    assert keyboard["enter"]["selected"] == ["true", "false", "false"]
    assert keyboard["afterEnter"]["focus"] == 1
    assert keyboard["afterEnter"]["open"] == [True, False, False]
    # Space opens the focused mark and closes the first, then Enter closes it.
    assert keyboard["space"]["open"] == [False, True, False]
    assert keyboard["space"]["shown"] == [False, True, False]
    assert keyboard["closeByKey"]["open"] == [False] * 3


def test_nothing_scrolls_sideways_at_390_and_the_marks_share_the_width(rendered):
    run = rendered["run"]
    for state in (run["narrowOpen"], run["narrowClosed"]):
        assert state["innerWidth"] == 390
        assert state["scrollWidth"] <= state["innerWidth"]
        assert all(box["left"] >= 0 and box["right"] <= 390 for box in state["markBoxes"])
        assert all(box["width"] > 100 for box in state["markBoxes"])
        # The row wraps rather than scrolls: the marks never overflow the card.
        assert all(box["right"] <= state["cardBox"]["right"] + 1 for box in state["markBoxes"])
    assert run["narrowSimilar"]["scrollWidth"] <= 390
    assert run["narrowSimilar"]["stripRight"] <= 390
    panel = run["narrowOpen"]["panelBox"]
    assert panel["left"] >= 0
    assert panel["right"] <= 390


def test_similar_runs_lists_the_other_runs_of_the_same_trial_name(rendered):
    similar = rendered["run"]["similar"]
    assert similar["found"], similar
    assert similar["line"].startswith("Run 8 of 10 stored with the trial name")
    assert TWENTY in similar["line"]
    assert list(similar["rows"]) == ["Findings", "Duration", "Sibling variant"]
    assert similar["stripLabel"] == f"Runs of {TWENTY}, latest first"
    tiles = similar["tiles"]
    assert len(tiles) == 10
    current = [tile for tile in tiles if tile["current"] == "true"]
    assert len(current) == 1
    assert current[0]["tag"] == "SPAN"
    assert current[0]["tag_text"] == "This run"
    assert tiles[0]["tag_text"] == "Latest"
    linked = [tile["href"] for tile in tiles if tile["href"]]
    assert len(linked) == 9
    assert all(href.startswith("#run=") for href in linked)
    assert f"#run={RUN_ID}" not in linked
    assert all(tile["label"] for tile in tiles)


def test_similar_runs_links_to_the_compare_view_and_the_sibling_variant(rendered):
    similar = rendered["run"]["similar"]
    hrefs = {link["href"]: link for link in similar["links"]}
    assert f"#compare={TWENTY}" in hrefs
    assert hrefs[f"#compare={TWENTY}"]["text"] == f"Compare all {TWENTY} runs"
    sibling = f"#compare={TWENTY.replace('-20', '-10')}"
    assert sibling in hrefs
    assert hrefs[sibling]["label"] == f"Compare {TWENTY.replace('-20', '-10')} runs"
    assert "previous run" in [link["text"] for link in similar["links"]]


def test_similar_runs_links_open_the_other_run_and_the_compare_page(rendered):
    followed = rendered["run"]["followed"]
    assert followed["run"]["hash"].startswith("#run=")
    assert followed["run"]["hash"] != f"#run={RUN_ID}"
    assert followed["run"]["title"] == TWENTY
    assert followed["compare"]["hash"] == f"#compare={TWENTY}"
    assert followed["compare"]["header"] == "Compare runs"
    assert followed["compare"]["name"].startswith("unitree-g1-stock-mujoco-out-and-back")


def test_a_run_with_no_other_run_of_its_trial_name_gets_no_similar_runs_card(rendered):
    lone = rendered["run"]["lone"]
    assert lone["similar"] is False
    assert lone["order"][0] == "Summary"
    assert lone["order"][-1] == "Provenance"


def _runs_named(name: str) -> list[dict]:
    """The example's stored runs of one trial name, earliest first."""
    index = json.loads((HISTORY / "index.json").read_text(encoding="utf-8"))
    runs = []
    for entry in index["runs"]:
        run = json.loads((HISTORY / entry["manifest"]).read_text(encoding="utf-8"))
        if run["trial"]["name"] == name:
            runs.append(run)
    return sorted(runs, key=lambda run: (run["started_at"], run["id"]))


def test_similar_runs_names_the_later_runs_and_links_the_latest(rendered):
    runs = _runs_named(TWENTY)
    at = [run["id"] for run in runs].index(RUN_ID)
    later = runs[at + 1 :]
    assert len(later) == 2
    similar = rendered["run"]["similar"]
    links = similar["lineLinks"]
    assert [link["href"] for link in links] == [f"#run={later[-1]['id']}"]
    assert similar["line"].endswith(
        f" 2 later runs are stored; the latest is {links[0]['text']} {later[-1]['verdict']}."
    )


def test_similar_runs_links_the_previous_run_and_the_sibling_run(rendered):
    runs = _runs_named(TWENTY)
    at = [run["id"] for run in runs].index(RUN_ID)
    previous = runs[at - 1]
    rows = rendered["run"]["similar"]["rowLinks"]
    assert rows["Findings"] == [{"text": "previous run", "href": f"#run={previous['id']}"}]
    sibling_name = TWENTY.replace("-20", "-10")
    started = runs[at]["started_at"]
    closest = [run for run in _runs_named(sibling_name) if run["started_at"] < started][-1]
    sibling = rows["Sibling variant"]
    assert [link["href"] for link in sibling] == [
        f"#compare={sibling_name}",
        f"#run={closest['id']}",
    ]


def test_an_evaluator_input_links_to_the_runs_own_copy_only_when_the_digest_matches(rendered):
    manifest = "trials/unitree-g1-stock-mujoco-hallway/evidence-manifest/manifest.json"
    quiet = rendered["run"]["quietEvidence"]
    assert quiet["notes"] == ["Evaluators"]
    (item,) = quiet["items"]
    assert item["text"].startswith(f"{manifest} (evidence-manifest)")
    assert item["links"] == [{"text": manifest, "href": quiet["files"][manifest]}]
    assert item["links"][0]["href"].endswith(manifest)
    # The copy rewrote this run's manifest, so its digest no longer matches the
    # one the evaluators stored: the input stays plain text.
    items = rendered["run"]["evidence"]["items"]
    assert len(items) == 3
    assert all(item["links"] == [] for item in items)
    assert all(item["text"].startswith("manifest.json (evidence-manifest)") for item in items)


def test_a_stored_video_plays_first_inside_run_details(rendered):
    page = rendered["video"]["page"]
    assert page["loaded"] is True
    assert page["players"] == 1
    assert page["order"][:2] == ["Summary", "Run details"]
    # The player is the first thing in the Run details card, above its table.
    assert page["inRunDetails"] is True
    assert page["firstAfterHeading"] == "trial-video"
    assert page["cardRows"] == 4
    attrs = page["attrs"]
    assert attrs["controls"] is True
    assert attrs["preload"] == "metadata"
    assert attrs["playsinline"] is True
    assert attrs["autoplay"] is False
    assert attrs["src"] == f"runs/{VIDEO_ID}/{VIDEO_PATH}"
    assert attrs["label"] == f"Screencast of {TWENTY}"
    # The sample is a 6 s, 640x480 file, and the browser decoded it.
    assert (attrs["width"], attrs["height"]) == (640, 480)
    assert round(attrs["duration"]) == 6
    assert attrs["fallback"] == f"Open the video file {VIDEO_NAME}"


def test_the_video_caption_is_the_stored_file_and_what_the_file_reports(rendered):
    page = rendered["video"]["page"]
    assert page["caption"] == f"{VIDEO_NAME} \u00b7 video/webm \u00b7 6 s \u00b7 640\u00d7480"
    assert page["captionLinks"] == [f"runs/{VIDEO_ID}/{VIDEO_PATH}"]
    for word in ("pass", "fail", "success", "satisf", "problem"):
        assert word not in page["caption"].lower()


def test_the_video_file_is_still_listed_under_files(rendered):
    files = dict(rendered["video"]["page"]["files"])
    assert files["video (" + TWENTY + ")"] == f"runs/{VIDEO_ID}/{VIDEO_PATH}"


def test_the_video_player_fits_a_phone_and_keeps_its_place(rendered):
    narrow = rendered["video"]["narrow"]
    assert narrow["inRunDetails"] is True
    assert narrow["firstAfterHeading"] == "trial-video"
    assert narrow["scrollWidth"] <= narrow["innerWidth"]
    box = narrow["attrs"]["box"]
    assert 200 < box["width"] <= narrow["innerWidth"]
    assert abs(box["height"] / box["width"] - 480 / 640) < 0.02
    wide = rendered["video"]["page"]["attrs"]["box"]
    assert wide["width"] <= 640 + 1


def test_the_video_player_is_keyboard_operable(rendered):
    assert rendered["video"]["page"]["attrs"]["tabbable"] is True
    after = rendered["video"]["afterSpace"]
    assert after["focused"] is True
    assert after["paused"] is False


def test_a_run_with_no_video_shows_no_player_and_no_placeholder(rendered):
    none = rendered["video"]["none"]
    assert none["players"] == 0
    assert none["figures"] == 0
    assert none["inRunDetails"] is False
    assert none["firstAfterHeading"] == "meta-table"
    assert none["cardRows"] == 4
    assert all(not name.startswith("video") for name, _ in none.get("files", []))


def test_a_video_with_no_trial_record_gets_a_run_details_card_holding_only_the_player(rendered):
    only = rendered["video"]["only"]
    assert only["order"][:2] == ["Summary", "Run details"]
    assert only["players"] == 1
    assert only["inRunDetails"] is True
    assert only["cardRows"] == 0
    assert only["attrs"]["readyState"] >= 1
    assert only["caption"].startswith(f"{VIDEO_NAME} \u00b7 video/webm")
