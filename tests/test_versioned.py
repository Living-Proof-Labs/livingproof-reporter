# SPDX-License-Identifier: Apache-2.0
"""Functional tests for versioned report publishing across whole-site deployments."""

import json
import shutil
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from click.testing import CliRunner
from livingproof_results import copy_golden, run_ids, verify_run

from livingproof_reporter.assemble import assemble
from livingproof_reporter.cli import report


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class Pages:
    def __init__(self, root: Path):
        self.root = root
        self.published = root / "published"
        self.published.mkdir()
        self.requests: list[str] = []
        pages = self

        class Handler(_Quiet):
            def do_GET(self):
                pages.requests.append(self.path)
                super().do_GET()

        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(Handler, directory=str(self.published))
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.count = 0

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}/project/"

    def results(self, label: str) -> Path:
        self.count += 1
        folder = copy_golden(self.root / f"results-{self.count}")
        run = Path(folder) / "runs" / run_ids(Path(folder))[0]
        manifest = json.loads((run / "run.json").read_text())
        manifest["trial"]["name"] = label
        (run / "run.json").write_text(json.dumps(manifest))
        verify_run(run)
        from livingproof_results import rebuild_index

        rebuild_index(Path(folder))
        return Path(folder)

    def deploy(self, version: str, *extra: str, viewer: bool = False):
        results = self.results(f"trial-{self.count + 1}-{version}")
        site = self.root / f"next-{self.count}"
        site.mkdir()
        args = ["versioned", "--version", version, "--output", str(site / "reports")]
        if viewer:
            rolling = self.root / f"rolling-{self.count}"
            assemble(results, rolling)
            before = {
                p.relative_to(rolling): p.read_bytes() for p in rolling.rglob("*") if p.is_file()
            }
            args += ["--viewer-dir", str(rolling)]
        else:
            args += ["--results-dir", str(results)]
        args += ["--previous-site", self.url, *extra]
        result = CliRunner().invoke(report, args)
        if viewer:
            after = {
                p.relative_to(rolling): p.read_bytes() for p in rolling.rglob("*") if p.is_file()
            }
            assert before == after
        if result.exit_code == 0:
            destination = self.published / "project"
            if destination.exists():
                shutil.rmtree(destination)
            site.rename(destination)
        return result

    def versions(self) -> set[str]:
        reports = self.published / "project" / "reports"
        catalog = json.loads((reports / "index.json").read_text())
        actual = {p.name for p in reports.iterdir() if p.is_dir()}
        assert actual == set(catalog["versions"])
        return actual

    def trial(self, version: str) -> str:
        viewer = self.published / "project" / "reports" / version
        index = json.loads((viewer / "index.json").read_text())
        assert len(index["runs"]) == 1
        run = json.loads((viewer / index["runs"][0]["manifest"]).read_text())
        assert (viewer / "index.html").is_file()
        return run["trial"]["name"]


@pytest.fixture
def pages(tmp_path):
    p = Pages(tmp_path)
    (p.published / "project").mkdir()
    yield p
    p.server.shutdown()
    p.server.server_close()
    p.thread.join()


def ok(result):
    assert result.exit_code == 0, result.output + repr(result.exception)


def test_carry_forward_replace_and_prune(pages):
    ok(pages.deploy("1.9.0", "--keep", "2"))
    first = (pages.published / "project/reports/1.9.0/index.json").read_bytes()

    # Removing the saved input proves the next publication uses the previous site.
    shutil.rmtree(pages.root / f"results-{pages.count}")
    ok(pages.deploy("1.10.0", "--keep", "2", viewer=True))
    assert pages.versions() == {"1.9.0", "1.10.0"}
    assert (pages.published / "project/reports/1.9.0/index.json").read_bytes() == first

    ok(pages.deploy("1.10.0", "--keep", "2"))
    assert pages.trial("1.10.0") == f"trial-{pages.count}-1.10.0"
    assert pages.versions() == {"1.9.0", "1.10.0"}

    pages.requests.clear()
    result = pages.deploy("2.0.0", "--keep", "2")
    ok(result)
    assert "Pruned versions: 1.9.0" in result.output
    assert pages.versions() == {"1.10.0", "2.0.0"}
    assert not any("/1.9.0/" in request for request in pages.requests)


def test_default_keeps_ten_versions(pages):
    for minor in range(11):
        ok(pages.deploy(f"3.{minor}.0"))
    assert pages.versions() == {f"3.{minor}.0" for minor in range(1, 11)}
    catalog = json.loads((pages.published / "project/reports/index.json").read_text())
    assert catalog["keep"] == 10


def test_missing_previous_file_fails_without_output(pages, tmp_path):
    ok(pages.deploy("1.0.0"))
    (pages.published / "project/reports/1.0.0/index.html").unlink()
    output = tmp_path / "failed"
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--version",
            "1.1.0",
            "--results-dir",
            str(pages.results("next")),
            "--output",
            str(output),
            "--previous-dir",
            str(pages.published / "project/reports"),
        ],
    )
    assert result.exit_code != 0
    assert "Previously published report file is missing" in result.output
    assert not output.exists()


@pytest.mark.parametrize(
    "extra",
    [
        ["--version", "../escape"],
        ["--keep", "0"],
    ],
)
def test_invalid_settings_are_refused(pages, tmp_path, extra):
    output = tmp_path / "invalid"
    args = {
        "--version": "1.0.0",
        "--results-dir": str(pages.results("input")),
        "--output": str(output),
    }
    args[extra[0]] = extra[1]
    result = CliRunner().invoke(
        report, ["versioned", *[item for pair in args.items() for item in pair]]
    )
    assert result.exit_code != 0
    assert not output.exists()
