# SPDX-License-Identifier: Apache-2.0
"""The trial screencast: which stored files the run page plays, and the sample's shape."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
from livingproof_results.run import default_layout

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "video_probe.mjs"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
VIDEO_RUN = "01a261fe-6640-7237-8288-1584d8c4fa28"
TRIAL = "unitree-g1-stock-mujoco-out-and-back-20"


def _probe(payload: dict) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _artifact(role: str, path: object, **more: object) -> dict:
    return {"id": str(path), "role": role, "path": path, **more}


@pytest.mark.usefixtures("node")
def test_only_stored_video_files_with_a_path_are_played():
    stored = [
        _artifact("observation", "trials/t/observation/o.mcap"),
        _artifact("video", "trials/t/video/t.webm", trial="t", media_type="video/webm"),
        _artifact("video", None),
        _artifact("video", ""),
        _artifact("file", "trials/t/video/not-a-video-role.webm"),
        "not an artifact",
        None,
    ]
    assert _probe({"artifacts": stored})["videos"] == [
        {"path": "trials/t/video/t.webm", "name": "t.webm", "trial": "t", "mediaType": "video/webm"}
    ]
    assert _probe({"artifacts": None})["videos"] == []
    assert _probe({"artifacts": []})["videos"] == []
    # A stored video with no trial or media type keeps them unset, not invented.
    (bare,) = _probe({"artifacts": [_artifact("video", "a/b.webm")]})["videos"]
    assert bare == {"path": "a/b.webm", "name": "b.webm", "trial": None, "mediaType": None}


@pytest.mark.usefixtures("node")
def test_the_facts_line_leaves_out_what_the_file_did_not_report():
    facts = _probe(
        {"facts": [[6, 640, 480], [None, 640, 480], [6, 0, 0], [None, 0, 0], [75, 1, 2]]}
    )
    assert facts["facts"] == [
        "6 s \u00b7 640\u00d7480",
        "640\u00d7480",
        "6 s",
        None,
        "1 min 15 s \u00b7 1\u00d72",
    ]


def test_the_page_draws_the_player_from_the_run_file_only():
    helper = (ROOT / "viewer" / "src" / "video.ts").read_text(encoding="utf-8")
    source = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    shipped = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'role !== "video"' in helper
    for text in (source, shipped):
        assert 'findArtifacts(run, { role: "video" })' in text
        assert 'preload = "metadata"' in text
        assert "innerHTML" not in text
        assert "autoplay" not in text.lower()


def test_the_sample_is_stored_like_real_evidence():
    run_dir = HISTORY / "runs" / VIDEO_RUN
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    (video,) = [a for a in run["artifacts"] if a["role"] == "video"]
    assert video["path"] == default_layout(f"{TRIAL}.webm", "video", trial=TRIAL)
    assert video["trial"] == TRIAL
    assert video["media_type"] == "video/webm"
    data = (run_dir / video["path"]).read_bytes()
    assert video["sha256"] == hashlib.sha256(data).hexdigest()
    assert data[:4] == b"\x1a\x45\xdf\xa3"  # EBML header: a WebM file
    assert len(data) < 200_000
    # No other run of the example stores a video.
    others = [
        p for p in (HISTORY / "runs").glob("*/run.json") if f"/{VIDEO_RUN}/" not in p.as_posix()
    ]
    assert others
    for path in others:
        assert all(a["role"] != "video" for a in json.loads(path.read_text("utf-8"))["artifacts"])
