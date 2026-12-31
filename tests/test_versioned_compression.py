# SPDX-License-Identifier: Apache-2.0
"""Compressed evidence remains discoverable by clients that do not run JavaScript."""

from __future__ import annotations

import functools
import gzip
import json
import threading
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

import pytest
from click.testing import CliRunner
from livingproof_results import copy_golden, rebuild_index, run_ids

from livingproof_reporter.assemble import assemble
from livingproof_reporter.cli import report


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def payload(size: int) -> bytes:
    return json.dumps({"data": "a" * size}).encode()


@pytest.mark.parametrize("threshold", [None, 40_000])
def test_public_json_stays_direct_and_compressed_blobs_have_a_manifest(tmp_path, threshold):
    source = Path(copy_golden(tmp_path / "source"))
    run_id = run_ids(source)[0]
    run = source / "runs" / run_id
    manifest = json.loads((run / "run.json").read_text())
    content = {
        "evaluators/example/result.json": (payload(1_100_000), "evaluator-result"),
        "evaluators/example/output/custom-result.json": (payload(1_100_000), "evaluator-result"),
        "evidence-manifest/trials/example/trial.json": (payload(1_100_000), "file"),
        "trial/summary.json": (payload(1_100_000), "file"),
        "review/linked.json": (payload(1_100_000), "file"),
        "observation/medium.json": (payload(50_000), "file"),
        "observation/large.json": (payload(1_100_000), "file"),
    }
    for name, (data, role) in content.items():
        path = run / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        manifest["artifacts"].append(
            {
                "path": name,
                "sha256": sha256(data).hexdigest(),
                "media_type": "application/json",
                "size_bytes": len(data),
                "title": name,
                "description": "Recorded evidence.",
                "role": role,
                "producer": "verifier",
            }
        )
    (run / "run.json").write_text(json.dumps(manifest))
    rebuild_index(source)

    site = tmp_path / "site"
    rolling = site / "docs" / "reports"
    assemble(source, rolling)
    review = rolling / "run" / run_id / "index.html"
    review.parent.mkdir(parents=True)
    review.write_text(
        '<!doctype html><html><head><meta charset="utf-8"></head><body>'
        f'<a href="../../runs/{run_id}/review/linked.json">Review evidence</a>'
        "</body></html>",
        encoding="utf-8",
    )
    rolling_index = (rolling / "index.json").read_bytes()

    args = [
        "versioned",
        "--version",
        "1.0.0",
        "--viewer-dir",
        str(rolling),
        "--output",
        str(site / "reports"),
        "--compress",
        "--compress-rolling",
        str(rolling),
    ]
    if threshold is not None:
        args += ["--compress-above-bytes", str(threshold)]
    result = CliRunner().invoke(report, args)
    assert result.exit_code == 0, result.output + repr(result.exception)
    assert (rolling / "index.json").read_bytes() == rolling_index

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def get(viewer: str, relative: str) -> bytes:
            with urlopen(f"{base}/{viewer}/{relative}") as response:
                assert response.status == 200
                return response.read()

        for viewer in ("reports/1.0.0", "docs/reports"):
            prefix = f"runs/{run_id}/"
            assert json.loads(get(viewer, prefix + "run.json"))["id"] == run_id
            evidence = json.loads(get(viewer, "evidence-manifest.json"))
            expected = {prefix + "observation/large.json"}
            if threshold is not None:
                expected.add(prefix + "observation/medium.json")
            assert set(evidence["files"]) == expected
            assert evidence["threshold_bytes"] == (1_000_000 if threshold is None else threshold)
            for name, (data, _) in content.items():
                original = prefix + name
                if original in expected:
                    entry = evidence["files"][original]
                    assert entry["encoding"] == "gzip"
                    assert entry["stored"] == original + ".report-gz"
                    stored = get(viewer, entry["stored"])
                    assert sha256(stored).hexdigest() == entry["stored_sha256"]
                    decoded = gzip.decompress(stored)
                    assert decoded == data
                    assert sha256(decoded).hexdigest() == entry["sha256"]
                    assert len(decoded) == entry["size_bytes"]
                else:
                    assert get(viewer, original) == data
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
