# SPDX-License-Identifier: Apache-2.0
"""Optional trial-data compression and manifest-only retrieval by HTTP clients."""

from __future__ import annotations

import functools
import gzip
import json
import threading
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen

import pytest
from click.testing import CliRunner
from livingproof_results import copy_golden, rebuild_index, run_ids

from livingproof_reporter.assemble import assemble
from livingproof_reporter.cli import report


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def encoded(size=1_000_100) -> bytes:
    return json.dumps({"observations": "x" * size}).encode()


def make_site(tmp_path: Path) -> tuple[Path, str, dict[str, bytes]]:
    source = Path(copy_golden(tmp_path / "source"))
    run_id = run_ids(source)[0]
    run = source / "runs" / run_id
    manifest = json.loads((run / "run.json").read_text(encoding="utf-8"))
    files = {
        "evidence-manifest/trials/walk one/trial.json": (encoded(), "file"),
        "evidence-manifest/trials/walk one/recording.json": (encoded(), "file"),
        "evidence-manifest/trials/small/trial.json": (encoded(100), "file"),
        "evidence-manifest/trials/walk one/summary.json": (encoded(), "file"),
        "evidence-manifest/trials/walk one/result.json": (encoded(), "evaluator-result"),
        "evidence-manifest/trials/linked/trial.json": (encoded(), "file"),
        "observation/samples.json": (encoded(), "file"),
    }
    for name, (data, role) in files.items():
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
    (run / "run.json").write_text(json.dumps(manifest), encoding="utf-8")
    rebuild_index(source)
    site = tmp_path / "site"
    rolling = site / "docs/reports"
    assemble(source, rolling)
    review = rolling / "run" / run_id / "index.html"
    review.parent.mkdir(parents=True)
    review.write_text(
        '<!doctype html><html><head><meta charset="utf-8"></head><body>'
        f'<a href="../../runs/{run_id}/evidence-manifest/trials/linked/trial.json">'
        "Linked trial</a></body></html>",
        encoding="utf-8",
    )
    return site, run_id, {f"runs/{run_id}/{name}": data for name, (data, _) in files.items()}


def publish(
    site: Path, version: str, rolling: Path, flags: list[str], previous: Path | None = None
):
    args = [
        "versioned",
        "--version",
        version,
        "--viewer-dir",
        str(rolling),
        "--output",
        str(site / "reports"),
        "--compress-rolling",
        str(rolling),
        *flags,
    ]
    if previous is not None:
        args += ["--previous-dir", str(previous)]
    result = CliRunner().invoke(report, args)
    assert result.exit_code == 0, result.output + repr(result.exception)
    return result


@pytest.mark.parametrize("mode", ["plain", "default-compression", "trial-compression"])
def test_trial_data_compression_is_opt_in(tmp_path, mode):
    site, run_id, content = make_site(tmp_path)
    rolling = site / "docs/reports"
    # Compressing only the configured rolling viewer is independent of version storage.
    plain_rolling = mode == "plain"
    flags = {
        "plain": [],
        "default-compression": ["--compress"],
        "trial-compression": ["--compress-trial-data"],
    }[mode]
    args = [
        "versioned",
        "--version",
        "1.0.0",
        "--viewer-dir",
        str(rolling),
        "--output",
        str(site / "reports"),
        *flags,
    ]
    if not plain_rolling:
        args += ["--compress-rolling", str(rolling)]
    before = (rolling / "index.json").read_bytes()
    result = CliRunner().invoke(report, args)
    assert result.exit_code == 0, result.output + repr(result.exception)
    assert (rolling / "index.json").read_bytes() == before

    prefix = f"runs/{run_id}/"
    expected = set()
    if mode != "plain":
        expected.add(prefix + "observation/samples.json")
    if mode == "trial-compression":
        expected.update(
            {
                prefix + "evidence-manifest/trials/walk one/trial.json",
                prefix + "evidence-manifest/trials/walk one/recording.json",
            }
        )
    viewers = [site / "reports/1.0.0"]
    if not plain_rolling:
        viewers.append(rolling)
    for viewer in viewers:
        for relative, data in content.items():
            if relative in expected:
                assert not (viewer / relative).exists()
                assert gzip.decompress((viewer / (relative + ".report-gz")).read_bytes()) == data
            else:
                assert (viewer / relative).read_bytes() == data
        if mode == "plain":
            assert not (viewer / "evidence-manifest.json").exists()
        else:
            manifest = json.loads((viewer / "evidence-manifest.json").read_text(encoding="utf-8"))
            assert set(manifest["files"]) == expected


def test_http_client_reads_every_compressed_file_using_only_the_manifest(tmp_path):
    site, run_id, content = make_site(tmp_path)
    publish(site, "1.0.0", site / "docs/reports", ["--compress-trial-data"])

    # Carry the compressed version forward unchanged into a later publication.
    later = tmp_path / "later"
    rolling = later / "docs/reports"
    original = tmp_path / "source"
    assemble(original, rolling)
    publish(later, "1.1.0", rolling, ["--compress"], previous=site / "reports")

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(later)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        manifest_url = (
            f"http://127.0.0.1:{server.server_address[1]}/reports/1.0.0/evidence-manifest.json"
        )
        with urlopen(manifest_url) as response:
            manifest = json.load(response)
        entries = manifest["files"]
        assert f"runs/{run_id}/evidence-manifest/trials/walk one/trial.json" in entries
        decoded_by_path = {}
        for logical_path, entry in entries.items():
            assert entry["path"] == logical_path
            assert entry["encoding"] == "gzip"
            assert entry["content_type"] == "application/json"
            with urlopen(urljoin(manifest_url, entry["stored"])) as response:
                assert response.status == 200
                stored = response.read()
            assert len(stored) == entry["stored_size_bytes"]
            assert sha256(stored).hexdigest() == entry["stored_sha256"]
            decoded = gzip.decompress(stored)
            assert len(decoded) == entry["size_bytes"]
            assert sha256(decoded).hexdigest() == entry["sha256"]
            decoded_by_path[logical_path] = decoded
        for logical_path, decoded in decoded_by_path.items():
            assert decoded == content[logical_path]
        assert (
            "walk%20one"
            in entries[f"runs/{run_id}/evidence-manifest/trials/walk one/trial.json"]["stored"]
        )
        # The later version uses the default and leaves its trial data uncompressed.
        later_trial = (
            later / "reports/1.1.0/runs" / run_id / "evidence-manifest/trials/walk one/trial.json"
        )
        assert (
            later_trial.read_bytes()
            == content[f"runs/{run_id}/evidence-manifest/trials/walk one/trial.json"]
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
