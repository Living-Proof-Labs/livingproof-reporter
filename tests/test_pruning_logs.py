# SPDX-License-Identifier: Apache-2.0
"""Every pruning path names each removed version and reports the reason and sizes."""

import functools
import json
import threading
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from click.testing import CliRunner

from livingproof_reporter import versioned_workflows as workflows
from livingproof_reporter.cli import report
from test_versioned_workflows import REPO, FakeGitHub, snapshot


def total(root: Path) -> int:
    return sum(p.lstat().st_size for p in root.rglob("*") if p.is_file())


def make_viewer(root: Path, size: int = 1000) -> Path:
    root.mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><html><head></head><body>report</body></html>")
    (root / "index.json").write_text(json.dumps({"runs": []}))
    (root / "data.bin").write_bytes(b"x" * size)
    return root


def publish(
    tmp_path: Path,
    previous: Path | None,
    number: int,
    version: str,
    *flags: str,
    previous_url: str | None = None,
) -> tuple[Path, object]:
    viewer = tmp_path / "viewer"
    if not viewer.exists():
        make_viewer(viewer, 1000 + number)
    site = tmp_path / f"site-{number}"
    site.mkdir()
    args = ["versioned", "--output", str(site / "reports")]
    if version:
        args += ["--version", version, "--viewer-dir", str(viewer)]
    else:
        args += ["--preserve-previous"]
    if previous_url:
        args += ["--previous-site", previous_url]
    elif previous:
        args += ["--previous-dir", str(previous / "reports")]
    return site, CliRunner().invoke(report, args + list(flags))


def history(tmp_path: Path, legacy: bool = False) -> Path:
    previous = None
    for n, version in enumerate(["1.0.0", "1.1.0", "1.2.0"]):
        previous, result = publish(tmp_path, previous, n, version)
        assert result.exit_code == 0, result.output
    assert previous is not None
    if legacy:
        path = previous / "reports/index.json"
        catalog = json.loads(path.read_text())
        for info in catalog["versions"].values():
            info.pop("size_bytes", None)
        path.write_text(json.dumps(catalog))
    return previous


def line_for(output: str, version: str) -> str:
    lines = [line for line in output.splitlines() if line.startswith(f"Pruned version {version} ")]
    assert len(lines) == 1, output
    return lines[0]


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("remote", [False, True])
def test_keep_pruning_logs_version_reason_and_sizes(tmp_path, monkeypatch, legacy, remote):
    previous = history(tmp_path, legacy)
    expected = {v: total(previous / "reports" / v) for v in ("1.0.0", "1.1.0")}
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    server = None
    requests: list[tuple[str, str]] = []
    url = None
    if remote:
        served = tmp_path / "served"
        served.mkdir()
        (served / "reports").symlink_to(previous / "reports", target_is_directory=True)

        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send_head(self):
                requests.append((self.command, self.path))
                return super().send_head()

        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Handler, directory=str(served))
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        site, result = publish(tmp_path, previous, 3, "1.3.0", "--keep", "2", previous_url=url)
    finally:
        if server:
            server.shutdown()
            server.server_close()
    assert result.exit_code == 0, result.output + repr(result.exception)
    assert not (site / "reports/1.0.0").exists()
    assert not (site / "reports/1.1.0").exists()
    for version, size in expected.items():
        line = line_for(result.stderr, version)
        assert "--keep 2" in line
        assert f"{size} bytes" in line
        assert "published site: " in line
        assert f"{total(site)} bytes" in line
        assert line in summary.read_text()
    if remote:
        assert not any(
            method == "GET"
            and ("/1.0.0/" in path or "/1.1.0/" in path)
            and not "files.json" in path
            for method, path in requests
        )
        if not legacy:
            assert not any("/1.0.0/" in path or "/1.1.0/" in path for _, path in requests)


def test_size_pruning_logs_site_sizes_and_limit(tmp_path, monkeypatch):
    previous = history(tmp_path)
    baseline, result = publish(tmp_path, previous, 4, "")
    assert result.exit_code == 0, result.output
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    size = total(previous / "reports/1.0.0")
    limit = total(baseline) - size + 500
    site, result = publish(tmp_path, previous, 3, "", "--max-site-size-mb", str(limit / 1_000_000))
    assert result.exit_code == 0, result.output + repr(result.exception)
    line = line_for(result.stderr, "1.0.0")
    assert "site size limit" in line
    assert f"version size: {size / 1_000_000:.2f} MB, {size} bytes" in line
    before = total(baseline)
    assert f"site before pruning: {before / 1_000_000:.2f} MB, {before} bytes" in line
    assert f"site after pruning: {total(site) / 1_000_000:.2f} MB, {total(site)} bytes" in line
    assert f"limit: {limit / 1_000_000:.2f} MB, {limit} bytes" in line
    assert before > limit
    assert line in summary.read_text()


def guard(site: Path, limit: int, *flags: str):
    return CliRunner().invoke(
        report,
        [
            "enforce-site-size",
            "--site-dir",
            str(site),
            "--overlay",
            "scenarios",
            "--max-site-size-mb",
            str(limit / 1_000_000),
            *flags,
        ],
    )


def test_overlay_guard_prunes_and_logs_with_overlay_sizes(tmp_path, monkeypatch):
    previous = history(tmp_path)
    site, result = publish(tmp_path, previous, 3, "", "--protect", "1.0.0")
    assert result.exit_code == 0, result.output
    before_overlay = total(site)
    make_viewer(site / "scenarios", 5000)
    overlay = total(site / "scenarios")
    removed = total(site / "reports/1.1.0")
    limit = total(site) - removed + 1000
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    result = guard(site, limit)
    assert result.exit_code == 0, result.output + repr(result.exception)
    catalog = json.loads((site / "reports/index.json").read_text())
    assert set(catalog["versions"]) == {"1.0.0", "1.2.0"}
    assert catalog["protected"] == ["1.0.0"]
    assert catalog["pruned_for_size"] == [{"version": "1.1.0", "size_bytes": removed}]
    assert not (site / "reports/1.1.0").exists()
    assert 'href="1.1.0/index.html"' not in (site / "reports/index.html").read_text()
    line = line_for(result.stderr, "1.1.0")
    assert "overlay size guard" in line
    for size in (removed, overlay, before_overlay + overlay, total(site), limit):
        assert f"{size} bytes" in line
    assert line in summary.read_text()
    assert total(site) <= limit


def test_overlay_guard_failure_restores_site(tmp_path):
    site = history(tmp_path)
    make_viewer(site / "scenarios", 5000)
    before = snapshot(site)
    result = guard(site, 1000)
    assert result.exit_code != 0
    assert "Nothing was published" in result.output
    assert "Pruned version" not in result.output
    assert snapshot(site) == before


def test_overlay_guard_leaves_small_site_unchanged(tmp_path):
    site = history(tmp_path)
    make_viewer(site / "scenarios")
    before = snapshot(site)
    result = guard(site, total(site))
    assert result.exit_code == 0, result.output
    assert snapshot(site) == before
    assert "Pruned version" not in result.stderr


def test_overlay_guard_compresses_before_pruning(tmp_path):
    previous = history(tmp_path)
    site = previous
    overlay = make_viewer(site / "scenarios/dispatch")
    trial = overlay / "runs/run-1/trial"
    trial.mkdir(parents=True)
    payload = json.dumps({"values": ["observation"] * 100000}).encode()
    (trial / "trial.json").write_bytes(payload)
    (overlay / "runs/run-1/run.json").write_text(
        json.dumps({"artifacts": [{"role": "trial", "path": "trial/trial.json"}]})
    )
    limit = total(site) - 500_000
    result = guard(site, limit, "--compress-trial-data")
    assert result.exit_code == 0, result.output + repr(result.exception)
    assert set(json.loads((site / "reports/index.json").read_text())["versions"]) == {
        "1.0.0",
        "1.1.0",
        "1.2.0",
    }
    assert (trial / "trial.json.report-gz").is_file()
    assert total(site) <= limit


def add_trial(version: Path, count: int = 100000) -> None:
    trial = version / "runs/run-1/trial"
    trial.mkdir(parents=True)
    (trial / "trial.json").write_text(json.dumps({"values": ["observation"] * count}))
    (version / "runs/run-1/run.json").write_text(
        json.dumps({"artifacts": [{"role": "trial", "path": "trial/trial.json"}]})
    )
    files = {
        p.relative_to(version).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in version.rglob("*")
        if p.is_file() and p != version / "files.json"
    }
    (version / "files.json").write_text(
        json.dumps({"files": files}, separators=(",", ":"), sort_keys=True)
    )


@pytest.mark.parametrize("outcome", ["pruned", "fits", "fails"])
def test_overlay_guard_preserves_historical_report_inventories(tmp_path, outcome):
    previous = history(tmp_path)
    site, result = publish(tmp_path, previous, 3, "", "--protect", "1.0.0")
    assert result.exit_code == 0, result.output
    for name in ("1.0.0", "1.1.0"):
        add_trial(site / "reports" / name)
    overlay = make_viewer(site / "scenarios/dispatch")
    if outcome == "fits":
        add_trial(overlay, 200000)
    before = {name: snapshot(site / "reports" / name) for name in ("1.0.0", "1.1.0", "1.2.0")}
    site_before = snapshot(site)
    if outcome == "pruned":
        limit = total(site) - total(site / "reports/1.1.0") + 1000
    elif outcome == "fits":
        limit = total(site) - 500_000
    else:
        limit = total(site / "reports/1.0.0") - 1000
    result = guard(site, limit, "--compress-trial-data")
    if outcome == "fails":
        assert result.exit_code != 0
        assert "Nothing was published" in result.output
        assert snapshot(site) == site_before
        return
    assert result.exit_code == 0, result.output + repr(result.exception)
    catalog = json.loads((site / "reports/index.json").read_text())
    assert catalog["protected"] == ["1.0.0"]
    expected = {"1.0.0", "1.2.0"} if outcome == "pruned" else set(before)
    assert set(catalog["versions"]) == expected
    for name in expected:
        assert snapshot(site / "reports" / name) == before[name]
    if outcome == "pruned":
        line = line_for(result.stderr, "1.1.0")
        assert "overlay size guard" in line
    else:
        assert (overlay / "runs/run-1/trial/trial.json.report-gz").is_file()
    assert total(site) <= limit


@pytest.mark.parametrize("missing", ["data.bin", "files.json"])
def test_unmeasurable_excluded_legacy_version_does_not_block_publish(
    tmp_path, monkeypatch, missing
):
    previous = history(tmp_path, legacy=True)
    (previous / "reports/1.0.0" / missing).unlink()
    retained = snapshot(previous / "reports/1.2.0")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    site, result = publish(tmp_path, previous, 3, "1.3.0", "--keep", "2")
    assert result.exit_code == 0, result.output + repr(result.exception)
    assert set(json.loads((site / "reports/index.json").read_text())["versions"]) == {
        "1.2.0",
        "1.3.0",
    }
    assert snapshot(site / "reports/1.2.0") == retained
    line = line_for(result.stderr, "1.0.0")
    assert "--keep 2" in line
    assert "size unknown" in line
    assert missing in line
    assert line in summary.read_text()


def test_missing_retained_legacy_file_still_blocks_publish(tmp_path):
    previous = history(tmp_path, legacy=True)
    (previous / "reports/1.2.0/data.bin").unlink()
    site, result = publish(tmp_path, previous, 3, "1.3.0", "--keep", "2")
    assert result.exit_code != 0
    assert not (site / "reports").exists()


@pytest.mark.parametrize("metadata", [True, False])
def test_workflow_version_excluded_before_publishing_is_logged(tmp_path, monkeypatch, metadata):
    gh = FakeGitHub(tmp_path)
    monkeypatch.setattr(workflows, "GitHub", lambda repository, token: gh)
    gh.add_run(10, "1.0.0", cases=1)
    first = gh.site("first", gh.results[10])

    def run(site, previous=None, keep=1):
        args = [
            "versioned",
            "--github-repository",
            REPO,
            "--github-workflow",
            "qualify.yml",
            "--output",
            str(site / "reports"),
            "--keep",
            str(keep),
        ]
        if previous is not None:
            args += ["--previous-dir", str(previous / "reports")]
        return CliRunner().invoke(report, args)

    assert run(first).exit_code == 0
    gh.add_run(20, "3.0.0", cases=1)
    gh.add_run(30, "2.0.0", cases=1)
    second = gh.site("second", gh.results[20])
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    excluded = {int(a["id"]) for a in gh.artifacts[30]}
    if metadata:
        for a in gh.artifacts[30]:
            a["size_in_bytes"] = len(gh.archives[int(a["id"])])
    original_download = gh.download

    def download(artifact_id):
        assert artifact_id not in excluded, "Downloaded an excluded workflow archive"
        return original_download(artifact_id)

    monkeypatch.setattr(gh, "download", download)
    result = run(second, first, keep=1)
    assert result.exit_code == 0, result.output + repr(result.exception)
    old = line_for(result.stderr, "1.0.0")
    assert f"{total(first / 'reports/1.0.0')} bytes" in old
    line = line_for(result.stderr, "2.0.0")
    assert "--keep 1" in line
    if metadata:
        size = sum(len(gh.archives[i]) for i in excluded)
        assert f"{size} bytes" in line
        assert "compressed archive size" in line
    else:
        assert "size unknown" in line
    assert line in summary.read_text()
    assert "2.0.0" in result.stdout
