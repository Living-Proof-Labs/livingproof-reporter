# SPDX-License-Identifier: Apache-2.0
"""Loopback server tests for static viewer and local results directory."""

import json
import shutil
import threading
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest
from livingproof_results import GOLDEN_RUN_ID, copy_golden, rebuild_index, schema_text

from livingproof_reporter import server as server_module
from livingproof_reporter import views as views_module
from livingproof_reporter.server import ReporterConfigError, create_server

ROOT = Path(__file__).resolve().parents[1]
SOURCE = {
    "kind": "github-actions-artifacts",
    "location": "Living-Proof-Labs/verification-report-template",
    "ref": "main",
}


def _fake_lantern_view(tmp_path: Path, monkeypatch) -> None:
    package = tmp_path / "pkgs" / f"lantern_srv_{tmp_path.name.replace('-', '_')}"
    (package / "view").mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "view" / "index.html").write_text(
        f"<!doctype html><html><head>{views_module.CSP_META}</head><body>ok</body></html>",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path / "pkgs"))
    module = package.name
    point = SimpleNamespace(
        name="example-lantern-check",
        load=lambda: __import__(module),
        dist=SimpleNamespace(name="example-lantern-check", version="0.0.1"),
    )
    monkeypatch.setattr(views_module, "_entry_points", lambda: [point])


def _capped_results_with_older_view(tmp_path: Path) -> tuple[Path, str]:
    folder = copy_golden(tmp_path / "results")
    older_manifest_path = folder / "runs" / GOLDEN_RUN_ID / "run.json"
    older = json.loads(older_manifest_path.read_text(encoding="utf-8"))
    older["evaluators"].append({**older["evaluators"][0], "id": "example-lantern-check"})
    older_manifest_path.write_text(json.dumps(older, indent=2) + "\n", encoding="utf-8")

    newer_id = "0193a8f0-0000-7000-8000-000000000020"
    newer_dir = folder / "runs" / newer_id
    shutil.copytree(folder / "runs" / GOLDEN_RUN_ID, newer_dir)
    newer = json.loads((newer_dir / "run.json").read_text(encoding="utf-8"))
    newer["id"] = newer_id
    newer["evaluators"] = [ev for ev in newer["evaluators"] if ev["id"] != "example-lantern-check"]
    (newer_dir / "run.json").write_text(json.dumps(newer, indent=2) + "\n", encoding="utf-8")
    return folder, newer_id


def test_serves_static_viewer_and_results_without_embedding_json():
    server = create_server(ROOT / "fixtures/local", host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        html = urlopen(f"{base}/").read().decode("utf-8")
        assert "<title>Living Proof Labs capability report</title>" in html
        assert "01a24dff-cd13-73cb-8d89-83c148deaabc" not in html
        assert "app.js" in html

        assert b"LivingProofRun" in urlopen(f"{base}/run-files.js").read()

        css = urlopen(f"{base}/style.css").read().decode("utf-8")
        assert ".run-button" in css

        index = json.loads(urlopen(f"{base}/index.json").read().decode("utf-8"))
        assert len(index["runs"]) == 1
        manifest = index["runs"][0]["manifest"]

        run_doc = json.loads(urlopen(f"{base}/{manifest}").read().decode("utf-8"))
        assert run_doc["id"] == "01a24dff-cd13-73cb-8d89-83c148deaabc"
        assert run_doc["verdict"] == "PASS"

        with pytest.raises(HTTPError) as exc_info:
            urlopen(f"{base}/../pyproject.toml")
        assert exc_info.value.code == 404
    finally:
        server.shutdown()
        server.server_close()


def test_serves_the_exact_schema_shipped_in_the_installed_results_package():
    server = create_server(ROOT / "fixtures/local", host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        served = urlopen(f"http://127.0.0.1:{port}/run.schema.json").read()
    finally:
        server.shutdown()
        server.server_close()
    assert served == schema_text().encode("utf-8")
    assert json.loads(served)["properties"]["format"]["const"].startswith("livingproof-run-result/")


def test_schema_comes_from_the_results_api_not_its_file_layout(monkeypatch):
    sentinel = '{"properties": {"format": {"const": "from-schema-text"}}}'
    monkeypatch.setattr(server_module, "schema_text", lambda: sentinel)
    server = create_server(ROOT / "fixtures/local", host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        served = urlopen(f"http://127.0.0.1:{port}/run.schema.json").read()
    finally:
        server.shutdown()
        server.server_close()
    assert served == sentinel.encode("utf-8")


def test_serve_collects_views_only_from_runs_listed_in_index(tmp_path, monkeypatch):
    _fake_lantern_view(tmp_path, monkeypatch)
    folder, newer_id = _capped_results_with_older_view(tmp_path)

    # Positive control: when the older run is listed, its registered view is served.
    rebuild_index(folder, limit=None, source=SOURCE)
    full_server = create_server(folder, host="127.0.0.1", port=0)
    thread = threading.Thread(target=full_server.serve_forever, daemon=True)
    thread.start()
    try:
        port = full_server.server_address[1]
        listing = json.loads(
            urlopen(f"http://127.0.0.1:{port}/evaluators/views.json").read().decode("utf-8")
        )
        assert "example-lantern-check" in listing["views"]
    finally:
        full_server.shutdown()
        full_server.server_close()

    # Capped index: only newer_id is listed, so the unlisted older run's view is not served.
    rebuild_index(folder, limit=1, source=SOURCE)
    seen: list[list[str]] = []
    real_stored = server_module.stored_evaluator_ids

    def spy_stored(results_dir, run_ids):
        ids = list(run_ids)
        seen.append(ids)
        return real_stored(results_dir, ids)

    monkeypatch.setattr(server_module, "stored_evaluator_ids", spy_stored)
    capped_server = create_server(folder, host="127.0.0.1", port=0)
    thread = threading.Thread(target=capped_server.serve_forever, daemon=True)
    thread.start()
    try:
        assert seen == [[newer_id]]
        port = capped_server.server_address[1]
        with pytest.raises(HTTPError) as exc_info:
            urlopen(f"http://127.0.0.1:{port}/evaluators/views.json")
        assert exc_info.value.code == 404
        with pytest.raises(HTTPError) as view_exc:
            urlopen(f"http://127.0.0.1:{port}/evaluators/example-lantern-check/view/index.html")
        assert view_exc.value.code == 404
    finally:
        capped_server.shutdown()
        capped_server.server_close()


def test_listed_run_ids_skips_unsafe_malformed_missing_and_duplicate_entries(tmp_path, monkeypatch):
    folder, newer_id = _capped_results_with_older_view(tmp_path)
    (folder / "index.json").unlink()
    assert server_module._listed_run_ids(folder) == []

    for bad in (b"not json", b"\xff\xfe", b"[]", b'{"runs": null}', b'{"runs": "oops"}'):
        (folder / "index.json").write_bytes(bad)
        assert server_module._listed_run_ids(folder) == []

    (folder / "runs" / "stray-file").write_text("not a dir", encoding="utf-8")
    (folder / "index.json").write_text(
        json.dumps(
            {
                "runs": [
                    "bad-entry",
                    {"id": 123},
                    {"id": "../outside"},
                    {"id": "nested/id"},
                    {"id": "back\\slash"},
                    {"id": "stray-file"},
                    {"id": "missing-run"},
                    {"id": newer_id},
                    {"id": newer_id},
                ]
            }
        ),
        encoding="utf-8",
    )
    assert server_module._listed_run_ids(folder) == [newer_id]

    # Symlinked run.json pointing at an unlisted run inside results_dir is ignored.
    alias_id = "0193a8f0-0000-7000-8000-000000000021"
    alias_dir = folder / "runs" / alias_id
    alias_dir.mkdir()
    (alias_dir / "run.json").symlink_to(folder / "runs" / GOLDEN_RUN_ID / "run.json")
    # Symlinked run directory pointing at an unlisted run inside results_dir is ignored.
    dir_alias_id = "0193a8f0-0000-7000-8000-000000000022"
    (folder / "runs" / dir_alias_id).symlink_to(folder / "runs" / GOLDEN_RUN_ID)
    (folder / "index.json").write_text(
        json.dumps({"runs": [{"id": alias_id}, {"id": dir_alias_id}, {"id": newer_id}]}),
        encoding="utf-8",
    )
    assert server_module._listed_run_ids(folder) == [newer_id]

    # Symlinked index.json (outside or inside results_dir) is ignored.
    outside = tmp_path / "outside-index.json"
    outside.write_text(json.dumps({"runs": [{"id": GOLDEN_RUN_ID}]}), encoding="utf-8")
    (folder / "index.json").unlink()
    (folder / "index.json").symlink_to(outside)
    assert server_module._listed_run_ids(folder) == []

    inside_index = folder / "other-index.json"
    inside_index.write_text(json.dumps({"runs": [{"id": GOLDEN_RUN_ID}]}), encoding="utf-8")
    (folder / "index.json").unlink()
    (folder / "index.json").symlink_to(inside_index)
    assert server_module._listed_run_ids(folder) == []

    # Symlinked or missing runs/ returns [] without enumerating the symlink target.
    (folder / "index.json").unlink()
    (folder / "index.json").write_text(
        json.dumps({"runs": [{"id": GOLDEN_RUN_ID}]}), encoding="utf-8"
    )

    def fail_run_ids(_results_dir):
        raise AssertionError("run_ids should not be called for missing or symlinked runs/")

    monkeypatch.setattr(server_module.livingproof_results, "run_ids", fail_run_ids)
    real_runs = tmp_path / "moved-runs"
    shutil.move(str(folder / "runs"), str(real_runs))
    assert server_module._listed_run_ids(folder) == []

    (folder / "runs").symlink_to(real_runs)
    assert server_module._listed_run_ids(folder) == []


def test_serve_skips_malformed_index_and_bad_listed_run_json(tmp_path, monkeypatch):
    _fake_lantern_view(tmp_path, monkeypatch)
    folder, newer_id = _capped_results_with_older_view(tmp_path)
    # Remove run.json from a listed run while keeping another valid listed run.
    (folder / "runs" / newer_id / "run.json").unlink()
    (folder / "index.json").write_text(
        json.dumps({"runs": [{"id": newer_id}, {"id": GOLDEN_RUN_ID}]}),
        encoding="utf-8",
    )
    server = create_server(folder, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        listing = json.loads(
            urlopen(f"http://127.0.0.1:{port}/evaluators/views.json").read().decode("utf-8")
        )
        assert "example-lantern-check" in listing["views"]
    finally:
        server.shutdown()
        server.server_close()

    # Malformed JSON, invalid UTF-8, non-object run.json, and non-list evaluators
    # skip only the bad run without dropping views from other valid listed runs.
    (folder / "index.json").write_text(
        json.dumps({"runs": [{"id": newer_id}, {"id": GOLDEN_RUN_ID}]}),
        encoding="utf-8",
    )
    for payload in (b"{corrupt", b"\xff\xfe", b"[]", b'{"evaluators": 123}'):
        (folder / "runs" / newer_id / "run.json").write_bytes(payload)
        shape_server = create_server(folder, host="127.0.0.1", port=0)
        thread = threading.Thread(target=shape_server.serve_forever, daemon=True)
        thread.start()
        try:
            port = shape_server.server_address[1]
            listing = json.loads(
                urlopen(f"http://127.0.0.1:{port}/evaluators/views.json").read().decode("utf-8")
            )
            assert "example-lantern-check" in listing["views"]
        finally:
            shape_server.shutdown()
            shape_server.server_close()

    # A per-run OSError while reading one listed run.json skips only that run.
    (folder / "runs" / newer_id / "run.json").write_text("{}", encoding="utf-8")
    real_stored = server_module.stored_evaluator_ids

    def fail_newer(results_dir, run_ids):
        ids = list(run_ids)
        if newer_id in ids:
            raise PermissionError("simulated unreadable run.json")
        return real_stored(results_dir, ids)

    monkeypatch.setattr(server_module, "stored_evaluator_ids", fail_newer)
    oserr_server = create_server(folder, host="127.0.0.1", port=0)
    thread = threading.Thread(target=oserr_server.serve_forever, daemon=True)
    thread.start()
    try:
        port = oserr_server.server_address[1]
        listing = json.loads(
            urlopen(f"http://127.0.0.1:{port}/evaluators/views.json").read().decode("utf-8")
        )
        assert "example-lantern-check" in listing["views"]
    finally:
        oserr_server.shutdown()
        oserr_server.server_close()

    # Unexpected OSError from _listed_run_ids falls back to serving no views.
    def fail_listing(_results_dir):
        raise PermissionError("simulated TOCTOU stat failure")

    with monkeypatch.context() as mp:
        mp.setattr(server_module, "_listed_run_ids", fail_listing)
        listing_err_server = create_server(folder, host="127.0.0.1", port=0)
        thread = threading.Thread(target=listing_err_server.serve_forever, daemon=True)
        thread.start()
        try:
            port = listing_err_server.server_address[1]
            with pytest.raises(HTTPError) as exc_info:
                urlopen(f"http://127.0.0.1:{port}/evaluators/views.json")
            assert exc_info.value.code == 404
        finally:
            listing_err_server.shutdown()
            listing_err_server.server_close()

    # Corrupt index.json falls back cleanly to serving no views.
    (folder / "index.json").write_text("{corrupt", encoding="utf-8")
    corrupt_server = create_server(folder, host="127.0.0.1", port=0)
    thread = threading.Thread(target=corrupt_server.serve_forever, daemon=True)
    thread.start()
    try:
        port = corrupt_server.server_address[1]
        with pytest.raises(HTTPError) as exc_info:
            urlopen(f"http://127.0.0.1:{port}/evaluators/views.json")
        assert exc_info.value.code == 404
    finally:
        corrupt_server.shutdown()
        corrupt_server.server_close()


def test_refuses_non_loopback_host(tmp_path):
    with pytest.raises(ReporterConfigError, match="non-loopback"):
        create_server(tmp_path, host="0.0.0.0", port=0)
