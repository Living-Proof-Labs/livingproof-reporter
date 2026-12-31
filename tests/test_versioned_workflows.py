# SPDX-License-Identifier: Apache-2.0
"""Functional tests for workflow versions, nested version directories, and compression."""

from __future__ import annotations

import base64
import gzip
import io
import json
import shutil
import zipfile
from hashlib import sha256
from pathlib import Path

from click.testing import CliRunner
from livingproof_results import copy_golden, golden_run, rebuild_index, verify_run

from livingproof_reporter import versioned_workflows as workflows
from livingproof_reporter.assemble import assemble
from livingproof_reporter.cli import report

REPO = "Example/robot-reports"
PREVIOUS = "https://docs.example.com/project/"
LARGE = json.dumps({"samples": [{"step": i, "value": i * 2} for i in range(3000)]}).encode()


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


class FakeGitHub:
    repository = REPO

    def __init__(self, root: Path):
        self.root = root
        self.runs: list[dict] = []
        self.artifacts: dict[int, list[dict]] = {}
        self.archives: dict[int, bytes] = {}
        self.results: dict[int, list[Path]] = {}
        self.versions: dict[str, str] = {}
        self.downloads: list[int] = []
        self.counter = 100

    def add_run(self, run_id: int, version: str, cases: int = 2, **overrides) -> list[str]:
        commit = f"{run_id:040x}"
        run = {
            "id": run_id,
            "head_sha": commit,
            "head_branch": "main",
            "head_repository": {"full_name": REPO},
            "event": "workflow_dispatch",
            "status": "completed",
            "conclusion": "success",
        }
        run.update(overrides)
        self.runs.append(run)
        self.versions[commit] = version
        self.artifacts[run_id] = []
        self.results[run_id] = []
        ids = []
        for case in range(cases):
            self.counter += 1
            result_id = f"0193a8f0-0000-7000-8000-{self.counter:012x}"
            store = self.root / "source" / result_id
            copy_golden(store)
            original = Path(golden_run(store))
            folder = original.parent / result_id
            manifest = read(original / "run.json")
            manifest["id"] = result_id
            manifest["trial"]["name"] = f"case-{case}"
            manifest["provenance"] = {
                "image": {"version": version},
                "ci_run_url": f"https://github.com/{REPO}/actions/runs/{run_id}",
            }
            large = original / "trial" / "large.json"
            large.write_bytes(LARGE)
            manifest["artifacts"].append(
                {
                    "path": "trial/large.json",
                    "sha256": sha256(LARGE).hexdigest(),
                    "media_type": "application/json",
                    "size_bytes": len(LARGE),
                    "title": "Large observations",
                    "description": "Recorded observations.",
                    "role": "file",
                    "producer": "verifier",
                }
            )
            (original / "run.json").write_text(json.dumps(manifest), encoding="utf-8")
            original.rename(folder)
            verify_run(folder)
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                for path in sorted(folder.rglob("*")):
                    if path.is_file():
                        archive.write(
                            path, f"runs/{result_id}/{path.relative_to(folder).as_posix()}"
                        )
            data = buffer.getvalue()
            artifact_id = self.counter
            self.archives[artifact_id] = data
            self.artifacts[run_id].append(
                {
                    "id": artifact_id,
                    "name": f"livingproof-results-{result_id}-r1",
                    "expired": False,
                    "digest": "sha256:" + sha256(data).hexdigest(),
                }
            )
            self.results[run_id].append(folder)
            ids.append(result_id)
        return ids

    def get(self, path: str):
        if path == "":
            return {"default_branch": "main"}
        if path.startswith("/contents/"):
            commit = path.split("ref=", 1)[1]
            text = f"env:\n  RUNTIME: ghcr.io/example/livingproof:{self.versions[commit]}@sha256:{'a' * 64}\n"
            return {"content": base64.b64encode(text.encode()).decode()}
        if path.startswith("/actions/workflows/qualify.yml/runs?"):
            return {"workflow_runs": sorted(self.runs, key=lambda r: r["id"], reverse=True)}
        if path.startswith("/actions/runs/"):
            run_id = int(path.split("/")[3])
            return {"artifacts": self.artifacts[run_id]}
        raise AssertionError(path)

    def download(self, artifact_id: int) -> bytes:
        self.downloads.append(artifact_id)
        return self.archives[artifact_id]

    def site(self, name: str, folders: list[Path]) -> Path:
        site = self.root / name
        source = self.root / (name + "-input")
        (source / "runs").mkdir(parents=True)
        for folder in folders:
            target = source / "runs" / folder.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(folder, target)
        rebuild_index(source)
        assemble(source, site / "docs" / "reports")
        return site


def snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def ids(site: Path, version: str) -> set[str]:
    return {r["id"] for r in read(site / "reports" / version / "index.json")["runs"]}


def test_workflow_publishes_full_versions_across_deployments(tmp_path, monkeypatch):
    gh = FakeGitHub(tmp_path)
    monkeypatch.setattr(workflows, "GitHub", lambda repository, token: gh)
    old = gh.add_run(10, "17.9.32", cases=3)
    first = gh.site("first", gh.results[10][:1])
    rolling_before = (first / "docs/reports/index.json").read_bytes()

    def publish(site, previous=None, keep=2):
        args = [
            "versioned",
            "--github-repository",
            REPO,
            "--github-workflow",
            "qualify.yml",
            "--output",
            str(site / "reports"),
            "--rolling-viewer",
            str(site / "docs/reports"),
            "--compress",
            "--compress-above-bytes",
            "32768",
            "--keep",
            str(keep),
        ]
        if previous is not None:
            args += ["--previous-dir", str(previous / "reports")]
        result = CliRunner().invoke(report, args)
        assert result.exit_code == 0, result.output + repr(result.exception)
        return result

    publish(first)
    assert ids(first, "17.9.32") == set(old)
    assert (first / "docs/reports/index.json").read_bytes() == rolling_before
    relative = f"runs/{old[0]}/trial/large.json"
    for viewer in (first / "reports/17.9.32", first / "docs/reports"):
        assert not (viewer / relative).exists()
        assert gzip.decompress((viewer / (relative + ".report-gz")).read_bytes()) == LARGE
        text = (viewer / "index.html").read_text()
        assert text.index("versioned-report-storage") < text.index('rel="preload"')

    previous_files = snapshot(first / "reports/17.9.32")
    for artifact in gh.artifacts[10]:
        artifact["expired"] = True
    del_archives = list(gh.artifacts[10])
    for artifact in del_archives:
        del gh.archives[artifact["id"]]

    new = gh.add_run(20, "17.9.33", cases=2)
    gh.add_run(30, "17.9.34", status="in_progress", conclusion=None)
    gh.add_run(31, "17.9.35", event="pull_request", head_branch="feature")
    second = gh.site("second", gh.results[20][:1])
    publish(second, first)
    assert set(read(second / "reports/index.json")["versions"]) == {"17.9.32", "17.9.33"}
    assert ids(second, "17.9.33") == set(new)
    assert snapshot(second / "reports/17.9.32") == previous_files

    # No new workflow run: republish the same versions without downloading artifacts.
    gh.downloads.clear()
    repeated = gh.site("repeated", gh.results[20][:1])
    publish(repeated, second)
    assert gh.downloads == []
    assert snapshot(repeated / "reports") == snapshot(second / "reports")

    # An older workflow run that finishes later is still published, and pruning
    # keeps only the newest versions.
    pending = next(run for run in gh.runs if run["id"] == 30)
    pending.update(status="completed", conclusion="success")
    latest = gh.add_run(40, "17.9.33", cases=1)
    third = gh.site("third", gh.results[40])
    publish(third, repeated)
    assert set(read(third / "reports/index.json")["versions"]) == {"17.9.33", "17.9.34"}
    assert ids(third, "17.9.33") == set(latest)
    assert not (third / "reports/17.9.32").exists()

    missing = third / "reports/17.9.34/index.html"
    missing.unlink()
    failed = gh.site("failed", gh.results[40])
    before = snapshot(failed)
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--github-repository",
            REPO,
            "--github-workflow",
            "qualify.yml",
            "--output",
            str(failed / "reports"),
            "--rolling-viewer",
            str(failed / "docs/reports"),
            "--compress",
            "--compress-above-bytes",
            "32768",
            "--previous-dir",
            str(third / "reports"),
            "--keep",
            "2",
        ],
    )
    assert result.exit_code != 0
    assert not (failed / "reports").exists()
    assert snapshot(failed) == before


def test_nested_versioned_reports_preserve_rolling_viewer(tmp_path):
    gh = FakeGitHub(tmp_path)
    run_ids = gh.add_run(10, "1.0.0", cases=1)
    site = gh.site("site", gh.results[10])
    viewer = site / "docs/reports"
    before = snapshot(viewer)
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--version",
            "1.0.0",
            "--viewer-dir",
            str(viewer),
            "--output",
            str(viewer / "reports"),
            "--compress",
            "--compress-above-bytes",
            "32768",
        ],
    )
    assert result.exit_code == 0, result.output + repr(result.exception)
    nested = viewer / "reports/1.0.0"
    assert {r["id"] for r in read(nested / "index.json")["runs"]} == set(run_ids)
    assert not (nested / "reports").exists()
    assert "This versioned report is no longer published" in (viewer / "404.html").read_text(
        encoding="utf-8"
    )
    after = {
        k: v
        for k, v in snapshot(viewer).items()
        if not k.startswith("reports/") and k != "404.html"
    }
    assert after == before

    refused = CliRunner().invoke(
        report,
        [
            "versioned",
            "--version",
            "1.0.0",
            "--viewer-dir",
            str(viewer),
            "--output",
            str(viewer / "other"),
        ],
    )
    assert refused.exit_code != 0
    assert not (viewer / "other").exists()
