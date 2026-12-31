# SPDX-License-Identifier: Apache-2.0
"""The published manual serves the generated 404 page for pruned demo versions."""

import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[3]
HTML = ROOT / "artifacts/manual/html"


class Pages(SimpleHTTPRequestHandler):
    def send_error(self, code, message=None, explain=None):
        if code != 404:
            super().send_error(code, message, explain)
            return
        data = (HTML / "404.html").read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        pass


def test_published_demo_serves_generated_page_for_pruned_versions():
    proof = json.loads((HTML / "versioned-reports/proof.json").read_text())
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Pages, directory=str(HTML)))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    checked = 0
    try:
        for case in proof["cases"]:
            name = case["case"]
            generated = HTML / "versioned-reports" / name / "404.html"
            assert "This versioned report is no longer published" in generated.read_text()
            for version in case["pruned"]:
                try:
                    urlopen(f"{base}/versioned-reports/{name}/reports/{version}/")
                except HTTPError as exc:
                    assert exc.code == 404
                    body = exc.read().decode("utf-8")
                else:
                    raise AssertionError(f"Pruned version {name}/{version} was published")
                assert "This versioned report is no longer published" in body
                assert "livingproof-versioned-reports-link" in body
                checked += 1
            preview = HTML / "versioned-reports" / name / "pruned-page-preview.html"
            assert preview.is_file() == bool(case["pruned"])
        with urlopen(f"{base}/versioned-reports/pruned/reports/index.html") as response:
            assert response.status == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    assert checked
