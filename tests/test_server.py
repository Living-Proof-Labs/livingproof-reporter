# SPDX-License-Identifier: Apache-2.0
"""Loopback server tests for static viewer and local results directory."""

import json
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from livingproof_reporter.server import ReporterConfigError, create_server

ROOT = Path(__file__).resolve().parents[1]


def test_serves_static_viewer_and_results_without_embedding_json():
    server = create_server(ROOT / "fixtures/local", host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        html = urlopen(f"{base}/").read().decode("utf-8")
        assert "<title>Living Proof Verification Report</title>" in html
        assert "01a24dff-cd13-73cb-8d89-83c148deaabc" not in html
        assert "app.js" in html

        js = urlopen(f"{base}/app.js").read().decode("utf-8")
        assert 'fetch("index.json"' in js

        css = urlopen(f"{base}/style.css").read().decode("utf-8")
        assert ".run-button" in css

        index = json.loads(urlopen(f"{base}/index.json").read().decode("utf-8"))
        assert len(index["runs"]) == 1
        run_path = index["runs"][0]["path"]

        run_doc = json.loads(urlopen(f"{base}/{run_path}").read().decode("utf-8"))
        assert run_doc["id"] == "01a24dff-cd13-73cb-8d89-83c148deaabc"
        assert run_doc["verdict"] == "PASS"

        with pytest.raises(HTTPError) as exc_info:
            urlopen(f"{base}/../pyproject.toml")
        assert exc_info.value.code == 404
    finally:
        server.shutdown()
        server.server_close()


def test_refuses_non_loopback_host(tmp_path):
    with pytest.raises(ReporterConfigError, match="non-loopback"):
        create_server(tmp_path, host="0.0.0.0", port=0)
