# SPDX-License-Identifier: Apache-2.0
"""Lock the package workflow contract without tying it to one Renovate SHA."""

import json
import re
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
PACKAGE_ACTION = "Living-Proof-Labs/pypi-action/.github/actions/package-python"


def _workflow(name: str) -> str:
    return (WORKFLOWS / f"{name}.yml").read_text(encoding="utf-8")


def _job(workflow: str, name: str) -> str:
    match = re.search(rf"(?ms)^  {name}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", workflow)
    assert match is not None, f"Missing job {name}"
    return match.group(1)


def _package_pin(job: str) -> str:
    pins = re.findall(rf"(?m)^ +uses: {re.escape(PACKAGE_ACTION)}@(\S+)", job)
    (pin,) = pins
    assert re.fullmatch(r"[0-9a-f]{40}", pin)
    assert "id: package" in job
    assert "out-dir: dist" in job
    assert "smoke-import: livingproof_reporter" in job
    return pin


def test_candidate_and_tagged_release_use_the_same_full_sha_pin() -> None:
    candidate = _job(_workflow("verify"), "package-candidate")
    release = _job(_workflow("release"), "package")
    assert _package_pin(candidate) == _package_pin(release)
    assert "version: ${{ needs.release-candidate.outputs.pep440-version }}" in candidate
    assert "version: ${{" not in release
    assert "ref: ${{ needs.release.outputs.git-tag }}" in release
    for job in (candidate, release):
        assert "fetch-depth: 0" in job and "fetch-tags: true" in job
        assert "persist-credentials: false" in job


def test_candidate_is_required_on_pr_and_merge_queue() -> None:
    verify = _workflow("verify")
    candidate = _job(verify, "package-candidate")
    gate = _job(verify, "verification-gate")
    assert "github.event_name == 'pull_request'" in candidate
    assert "github.event_name == 'merge_group'" in candidate
    assert "!cancelled()" in candidate
    assert "needs.release-candidate.result == 'skipped'" in candidate
    assert "ref: ${{ github.event.pull_request.head.sha || github.sha }}" in candidate
    assert "path: dist/" in candidate and "if-no-files-found: error" in candidate
    for key in ("version", "wheel-name", "wheel-sha256"):
        assert f"{key}: ${{{{ steps.package.outputs.{key} }}}}" in candidate
    assert "artifact-id: ${{ steps.candidate.outputs.artifact-id }}" in candidate
    assert "needs: [verify, manual, release-candidate, package-candidate]" in gate
    assert "required-jobs: verify, manual, release-candidate, package-candidate" in gate
    skips = json.loads(gate.split("allowed-skips: '", 1)[1].split("'", 1)[0])
    assert skips == {
        "push": ["release-candidate", "package-candidate"],
        "workflow_dispatch": ["release-candidate", "package-candidate"],
        "merge_group": ["release-candidate"],
    }


def test_viewer_is_in_the_sealed_github_release_but_not_in_pypi() -> None:
    release = _workflow("release")
    package = _job(release, "package")
    publish = _job(release, "publish")
    assert package.index(PACKAGE_ACTION) < package.index("python3 tools/viewer_tarball.py")
    assert package.index("python3 tools/viewer_tarball.py") < package.index("id: assets")
    assert "steps.package.outputs.wheel-sha256" in package
    assert "sha256sum --strict -c SHA256SUMS" in publish
    assert "dist/*.whl\n" in publish and "dist/*.tar.gz\n" in publish
    assert "dist/SHA256SUMS\n" in publish

    pypi = _job(_workflow("publish-pypi"), "prepare")
    assert ' --pattern "livingproof_reporter-${VERSION}-py3-none-any.whl"' in pypi
    assert ' --pattern "livingproof_reporter-${VERSION}.tar.gz"' in pypi
    assert "livingproof-reporter-viewer" not in pypi


def _setup_pin(job: str, action: str) -> re.Match[str]:
    if action == "actions/setup-node":
        pattern = (
            rf"(?m)^ +(?:- )?uses: {re.escape(action)}@(?P<pin>\S+) # v\d+\.\d+\.\d+\n"
            r" +with:\n"
            r" +node-version: (?P<version>\d+)\s*$"
        )
    else:
        pattern = (
            rf"(?m)^ +(?:- )?uses: {re.escape(action)}@(?P<pin>\S+) # v\d+\.\d+\.\d+\n"
            r" +with:\n"
            r" +version: '(?P<version>[^']+)'\s*$"
        )
    matches = list(re.finditer(pattern, job))
    assert len(matches) == 1, f"{action} should be set up once"
    return matches[0]


def _packaging_jobs() -> tuple[str, str]:
    verify = _workflow("verify")
    return _job(verify, "package-candidate"), _job(_workflow("release"), "package")


def test_packaging_jobs_rebuild_the_viewer_before_packing() -> None:
    """The wheel and the release tarball are packed after a fresh viewer build."""
    verify_job = _job(_workflow("verify"), "verify")
    candidate, release = _packaging_jobs()
    node = _setup_pin(verify_job, "actions/setup-node")
    task_setup = _setup_pin(verify_job, "go-task/setup-task")
    assert node.group("version") == "24"
    for job in (candidate, release):
        found_node = _setup_pin(job, "actions/setup-node")
        found_task = _setup_pin(job, "go-task/setup-task")
        assert (found_node.group("pin"), found_node.group("version")) == (
            node.group("pin"),
            "24",
        )
        assert (found_task.group("pin"), found_task.group("version")) == (
            task_setup.group("pin"),
            task_setup.group("version"),
        )
    for job in (candidate, release):
        install = job.index("npm ci --ignore-scripts --prefix viewer")
        build = job.index("task viewer:build")
        package = job.index(PACKAGE_ACTION)
        assert job.index("actions/setup-node@") < install
        assert job.index("go-task/setup-task@") < build
        lines = job[install:].splitlines()
        assert lines[0].strip() == "npm ci --ignore-scripts --prefix viewer"
        assert lines[1].strip() == "task viewer:build"
        assert install < build < package
    tarball = release.index("python3 tools/viewer_tarball.py")
    assert release.index("task viewer:build") < tarball


def test_system_test_is_non_required_and_uses_pinned_shared_workflow():
    verify = _workflow("verify")
    system = _job(verify, "system-test")
    gate = _job(verify, "verification-gate")
    assert "name: system-test (not required)" in system
    assert "needs: [package-candidate]" in system
    assert "candidate-artifact: ${{ needs.package-candidate.outputs.artifact-name }}" in system
    assert "image-ref:" not in system
    use = re.search(
        r"^    uses: Living-Proof-Labs/livingproof/\.github/workflows/system-test\.yml@([0-9a-f]{40}) # v\d+\.\d+\.\d+$",
        system,
        re.MULTILINE,
    )
    assert use, (
        "system-test must pin Living-Proof-Labs/livingproof/.github/workflows/system-test.yml to a 40-hex SHA and tag comment"
    )
    needs = re.search(r"^    needs: \[([^\n]+)\]", gate, re.MULTILINE)
    required = re.search(r"^          required-jobs: ([^\n]+)", gate, re.MULTILINE)
    assert needs and required
    assert "system-test" not in needs[1].split(", ")
    assert "system-test" not in required[1].split(", ")
