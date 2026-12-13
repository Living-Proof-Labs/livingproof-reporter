# SPDX-License-Identifier: Apache-2.0
"""The Evidence section links observation files the open run already stores."""

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "evidence_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
G1 = (
    ROOT
    / "fixtures"
    / "design"
    / "g1-hallway"
    / "runs"
    / "01a25f2c-0fd3-7286-9922-c10e236e02be"
    / "run.json"
)
G1_MANIFEST = "runs/01a25f2c-0fd3-7286-9922-c10e236e02be/run.json"
G1_MCAP = "trials/unitree-g1-stock-mujoco-hallway/observation/observations.mcap"
G1_DIGEST = "cedcc48bd89ea530c39762248dab5c204878b00b77db0141771e1b11bd5cff5a"
LOCAL = ROOT / "fixtures" / "local" / "runs" / "01a24dff-cd13-73cb-8d89-83c148deaabc" / "run.json"
SYSTEM_TRIAL = "livingproof-integration-fixture"
SYSTEM_FILES = (
    f"trials/{SYSTEM_TRIAL}/observation/observations.mcap",
    f"trials/{SYSTEM_TRIAL}/observation/sim-observations.mcap",
)

pytestmark = pytest.mark.usefixtures("node")


def _view(artifacts: object, manifest: str | None = None) -> dict:
    payload: dict[str, object] = {"artifacts": artifacts}
    if manifest is not None:
        payload["manifest"] = manifest
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _run(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_g1_hallway_links_the_stored_observation():
    view = _view(_run(G1)["artifacts"], G1_MANIFEST)
    assert view["rows"] == [
        {
            "path": G1_MCAP,
            "trial": "unitree-g1-stock-mujoco-hallway",
            "mediaType": "application/x-mcap",
            "digest": G1_DIGEST,
        }
    ]
    expected = f"runs/01a25f2c-0fd3-7286-9922-c10e236e02be/{G1_MCAP}"
    assert view["urls"] == [expected]
    assert view["fileUrls"] == [expected]
    assert "://" not in expected
    assert not expected.startswith("/")


@pytest.mark.parametrize("case", ["fail", "pass", "advisory"])
def test_system_test_runs_keep_both_observation_files(case: str):
    store = ROOT / "fixtures" / "system-test" / case
    index = json.loads((store / "index.json").read_text(encoding="utf-8"))
    manifest = index["runs"][0]["manifest"]
    run = json.loads((store / manifest).read_text(encoding="utf-8"))
    stored = [item for item in run["artifacts"] if item["role"] == "observation"]
    view = _view(run["artifacts"], manifest)
    assert [row["path"] for row in view["rows"]] == list(SYSTEM_FILES)
    assert view["rows"] == [
        {
            "path": path,
            "trial": SYSTEM_TRIAL,
            "mediaType": "application/x-mcap",
            "digest": artifact["sha256"],
        }
        for path, artifact in zip(SYSTEM_FILES, stored, strict=True)
    ]
    folder = manifest[: manifest.rindex("/") + 1]
    assert view["urls"] == [folder + path for path in SYSTEM_FILES]
    assert view["urls"] == view["fileUrls"]
    assert len(view["rows"]) == 2


def test_the_local_fixture_stores_no_observation():
    view = _view(_run(LOCAL)["artifacts"], "runs/01a24dff-cd13-73cb-8d89-83c148deaabc/run.json")
    assert view["rows"] == []
    assert view["urls"] == []
    assert view["fileUrls"] == []


def test_missing_fields_stay_off_and_other_roles_are_ignored():
    view = _view(
        [
            {
                "role": "evidence-manifest",
                "path": "manifest.json",
                "trial": "t",
                "media_type": "application/json",
                "sha256": "abc",
            },
            {"role": "observation"},
            {"role": "observation", "path": ""},
            {"role": "observation", "path": "only-path.mcap"},
            {
                "role": "observation",
                "path": "typed.mcap",
                "trial": "",
                "media_type": 1,
                "sha256": None,
            },
            {"role": "observations", "path": "plural.mcap", "sha256": "should-not-appear"},
            "not-an-artifact",
            {"role": "observation", "path": "later.mcap", "trial": "named-trial"},
        ]
    )
    assert view["rows"] == [
        {
            "path": "only-path.mcap",
            "trial": None,
            "mediaType": None,
            "digest": None,
        },
        {
            "path": "typed.mcap",
            "trial": None,
            "mediaType": None,
            "digest": None,
        },
        {
            "path": "later.mcap",
            "trial": "named-trial",
            "mediaType": None,
            "digest": None,
        },
    ]
    rendered = json.dumps(view)
    assert "should-not-appear" not in rendered
    assert "manifest.json" not in rendered
    assert "plural.mcap" not in rendered
    assert "abc" not in rendered


def test_a_non_list_does_not_invent_an_observation():
    assert _view(None)["rows"] == []
    assert _view({})["rows"] == []
    assert _view("observations.mcap")["rows"] == []


def test_the_shipped_page_lists_observation_files_in_the_files_card():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    source = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    helper = (ROOT / "viewer" / "src" / "evidence.ts").read_text(encoding="utf-8")
    style = (STATIC / "style.css").read_text(encoding="utf-8")
    css = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    for text in (app, source):
        # One Files card lists every saved file, observations included. The old
        # Evidence card is gone; the helper still decides whether the Run details
        # note points at the Files card.
        assert 'sectionCard("Evidence")' not in text
        assert 'sectionCard("Files")' in text
        assert "findArtifacts(run, { role: ROLE_OBSERVATION })" in text
        assert "observationRows(" in text
        assert "textContent" in text
        assert "innerHTML" not in text
        files_card = text[text.index('sectionCard("Files")') : text.index("const manifestPath")]
        assert "artifactLabel(run, artifact)" in files_card
        assert "sha256" not in files_card
        assert "shortIdNode" not in files_card
        assert "copyButton" not in files_card
        assert 'createElement("video")' not in files_card
    assert "hasRole(record, ROLE_OBSERVATION)" in helper
    assert "sha256" in helper
    assert "media_type" in helper
    assert "video" not in helper
    block = ".evidence {\n  min-width: 0;\n}"
    for text in (style, css):
        assert block in text
        assert "overflow-wrap: anywhere;" in text
