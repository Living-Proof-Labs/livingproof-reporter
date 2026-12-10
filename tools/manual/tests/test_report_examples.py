# SPDX-License-Identifier: Apache-2.0
"""Follow the rendered example and gallery links in a preview and at the Pages project path."""

import json
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urljoin
from urllib.request import urlopen

import pytest

ROOT = Path(__file__).resolve().parents[3]
HTML = ROOT / "artifacts/manual/html"


@pytest.mark.parametrize("prefix", ["", "livingproof-reporter/"])
def test_home_links_to_saved_results(tmp_path, prefix):
    if prefix:
        (tmp_path / prefix).symlink_to(HTML, target_is_directory=True)
    directory = tmp_path if prefix else HTML
    handler = partial(SimpleHTTPRequestHandler, directory=directory)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            home = f"http://127.0.0.1:{server.server_port}/{prefix}"
            with urlopen(home) as response:
                links = dict(
                    re.findall(r'<a href="([^"]+)">([^<]+ report)</a>', response.read().decode())
                )
            for case, label in [("pass", "Passing"), ("fail", "Failing"), ("advisory", "Advisory")]:
                (href,) = [href for href, text in links.items() if text == f"{label} report"]
                report = urljoin(home, href)
                assert report == urljoin(home, f"examples/{case}/")
                with urlopen(report) as response:
                    assert b"app.js" in response.read()
                fixture = ROOT / "fixtures/system-test" / case
                with urlopen(urljoin(report, "index.json")) as response:
                    index = response.read()
                assert index == (fixture / "index.json").read_bytes()
                manifest = json.loads(index)["runs"][0]["manifest"]
                with urlopen(urljoin(report, manifest)) as response:
                    assert response.read() == (fixture / manifest).read_bytes()
            (href,) = [href for href, text in links.items() if text == "G1 hallway report"]
            report = urljoin(home, href)
            assert report == urljoin(home, "gallery/g1-hallway/")
            with urlopen(report) as response:
                assert b"app.js" in response.read()
            fixture = ROOT / "fixtures/design/g1-hallway"
            with urlopen(urljoin(report, "index.json")) as response:
                index = response.read()
            assert index == (fixture / "index.json").read_bytes()
            manifest = json.loads(index)["runs"][0]["manifest"]
            with urlopen(urljoin(report, manifest)) as response:
                assert response.read() == (fixture / manifest).read_bytes()
        finally:
            server.shutdown()
            thread.join()
