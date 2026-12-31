# SPDX-License-Identifier: Apache-2.0
"""Publish every saved result of completed default-branch GitHub workflow runs by version."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from typing import Any

from .versioned import (
    DEFAULT_KEEP,
    DEFAULT_MAX_SITE_SIZE_MB,
    VersionedReportError,
    _catalog,
    _encode,
    _files,
    _format_size,
    _Previous,
    _tree_size,
    _version_key,
    build_versioned,
    protected_versions,
    retain_versions,
    validate_size_limit,
)

RUN_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ARTIFACT = re.compile(
    r"livingproof-results-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
    r"-r([1-9][0-9]*)"
)
RUNTIME = re.compile(
    r"^\s*RUNTIME:\s*['\"]?[^\s'\"]+:([0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?)"
    r"(?:@sha256:[0-9a-f]{64})?['\"]?\s*(?:#.*)?$",
    re.MULTILINE,
)


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            old = urllib.parse.urlsplit(req.full_url)
            new = urllib.parse.urlsplit(redirected.full_url)
            if (old.scheme, old.netloc) != (new.scheme, new.netloc):
                redirected.remove_header("Authorization")
        return redirected


class GitHub:
    def __init__(self, repository: str, token: str = ""):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or any(
            p in (".", "..") for p in repository.split("/")
        ):
            raise VersionedReportError("--github-repository must be owner/repo.")
        self.repository = repository
        self.token = token
        self.opener = urllib.request.build_opener(_Redirect())

    def _read(self, path: str) -> bytes:
        url = f"https://api.github.com/repos/{self.repository}{path}"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "livingproof-reporter",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(url, headers=headers)
        try:
            with self.opener.open(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and path.startswith("/contents/"):
                raise FileNotFoundError(path) from exc
            raise VersionedReportError(f"Could not read {url}: HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise VersionedReportError(f"Could not read {url}: {exc.reason}") from exc

    def get(self, path: str) -> dict[str, Any]:
        return json.loads(self._read(path))

    def download(self, artifact_id: int) -> bytes:
        return self._read(f"/actions/artifacts/{artifact_id}/zip")


def _recorded_version(manifest: dict[str, Any]) -> str:
    provenance = manifest.get("provenance") or {}
    version = (provenance.get("image") or {}).get("version")
    if not version:
        for package in provenance.get("packages") or []:
            if package.get("distribution") == "livingproof":
                version = package.get("version")
                break
    if not isinstance(version, str):
        raise VersionedReportError(
            f"Run {manifest.get('id')} records no valid livingproof version."
        )
    _version_key(version)
    return version


def _workflow_run(manifest: dict[str, Any], repository: str) -> int | None:
    url = (manifest.get("provenance") or {}).get("ci_run_url") or ""
    prefix = f"https://github.com/{repository}/actions/runs/"
    if not isinstance(url, str) or not url.casefold().startswith(prefix.casefold()):
        return None
    tail = url[len(prefix) :].split("/")[0]
    return int(tail) if tail.isdigit() else None


def _extract(gh: GitHub, artifact: dict[str, Any], destination: Path) -> Path:
    match = ARTIFACT.fullmatch(str(artifact["name"]))
    if match is None:
        raise VersionedReportError(f"Invalid results artifact: {artifact.get('name')}")
    run_id = match.group(1)
    data = gh.download(int(artifact["id"]))
    digest = artifact.get("digest")
    if digest and digest != "sha256:" + sha256(data).hexdigest():
        raise VersionedReportError(f"Artifact {artifact['id']} failed its digest check.")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            name = info.filename.rstrip("/")
            parts = name.split("/")
            if (
                chr(92) in name
                or ":" in name
                or any(p in ("", ".", "..") for p in parts)
                or stat.S_ISLNK(info.external_attr >> 16)
            ):
                raise VersionedReportError(f"Unsafe archive entry path: {info.filename}")
            if info.is_dir() or len(parts) < 3 or parts[0] != "runs":
                continue
            if parts[1] != run_id:
                raise VersionedReportError(
                    f"Artifact {artifact['name']} contains another run: {parts[1]}"
                )
            target = destination.joinpath(*parts[1:])
            if target.exists():
                raise VersionedReportError(f"Duplicate archive entry: {info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(info))
    if not (destination / run_id / "run.json").is_file():
        raise VersionedReportError(f"Artifact {artifact['name']} contains no run {run_id}.")
    return destination / run_id


def _artifacts(gh: GitHub, run_id: int) -> list[dict[str, Any]]:
    selected: dict[str, tuple[int, dict[str, Any]]] = {}
    page = 1
    while True:
        data = gh.get(f"/actions/runs/{run_id}/artifacts?per_page=100&page={page}")
        batch = data.get("artifacts") or []
        for artifact in batch:
            match = ARTIFACT.fullmatch(str(artifact.get("name") or ""))
            if match:
                result_id, revision = match.group(1), int(match.group(2))
                old = selected.get(result_id)
                if old is None or revision > old[0]:
                    selected[result_id] = (revision, artifact)
        if len(batch) < 100:
            break
        page += 1
    return [selected[k][1] for k in sorted(selected)]


def build_workflow_versioned(
    *,
    repository: str,
    workflow: str,
    output: Path,
    keep: int = DEFAULT_KEEP,
    previous_site: str | None = None,
    previous_dir: Path | None = None,
    rolling_viewer: Path | None = None,
    compress: bool = False,
    compress_rolling: bool = False,
    gh: GitHub | None = None,
    protect: tuple[str, ...] | list[str] = (),
    max_site_size_mb: float = DEFAULT_MAX_SITE_SIZE_MB,
    site_dir: Path | None = None,
    compress_above_bytes: int = 1_000_000,
    compress_trial_data: bool = False,
) -> dict[str, Any]:
    """Build workflow versions, carrying earlier published versions forward."""
    import livingproof_results

    from .assemble import AssembleError, assemble

    protected = protected_versions(protect)
    validate_size_limit(max_site_size_mb)
    if not workflow or "/" in workflow or workflow in (".", ".."):
        raise VersionedReportError("--github-workflow must be a workflow filename or ID.")
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 1:
        raise VersionedReportError("--keep must be a positive integer, for example 10.")
    if previous_site and previous_dir:
        raise VersionedReportError("Provide only one of --previous-site or --previous-dir.")
    output = Path(output).absolute()
    if output.is_symlink() or (output.exists() and (not output.is_dir() or any(output.iterdir()))):
        raise VersionedReportError(f"Output {output} must be a new or empty directory.")

    gh = gh or GitHub(
        repository, os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    )
    previous_reader = None
    if previous_site:
        previous_reader = _Previous(previous_site, False)
    elif previous_dir:
        previous_reader = _Previous(str(previous_dir), True)
    existing = _catalog(previous_reader)
    previous_raw = previous_reader.read("index.json") if previous_reader else None
    previous = json.loads(previous_raw) if previous_raw is not None else None
    workflow_id = f"{repository}:{workflow}"
    if previous is not None and previous.get("workflow") not in (None, workflow_id):
        raise VersionedReportError(
            f"Previous reports belong to {previous.get('workflow')}, not {workflow_id}."
        )

    rolling_runs: dict[str, dict[str, Any]] = {}
    rolling = Path(rolling_viewer) if rolling_viewer is not None else None
    if rolling is not None:
        index = json.loads((rolling / "index.json").read_text(encoding="utf-8"))
        for entry in index.get("runs", []):
            run_id = str(entry.get("id", ""))
            if not RUN_ID.fullmatch(run_id):
                raise VersionedReportError(f"Invalid run identifier in rolling index: {run_id}")
            rolling_runs[run_id] = json.loads(
                (rolling / "runs" / run_id / "run.json").read_text(encoding="utf-8")
            )

    known: dict[int, str] = {}
    for version, entry in existing.items():
        if "workflow_run" in entry:
            known[int(entry["workflow_run"])] = version
    for manifest in rolling_runs.values():
        run_number = _workflow_run(manifest, repository)
        if run_number is not None:
            try:
                known.setdefault(run_number, _recorded_version(manifest))
            except VersionedReportError:
                pass

    output.parent.mkdir(parents=True, exist_ok=True)
    # Keep temporary work outside the eventual site when possible is not required:
    # this directory is removed before returning.
    with tempfile.TemporaryDirectory(prefix=".workflow-reports-") as tmp:
        work = Path(tmp)
        branch = gh.get("")["default_branch"]
        through = int(previous.get("through_run", 0)) if previous else 0
        highest = through
        pending: set[int] = {int(n) for n in (previous or {}).get("pending_runs", [])}
        unfinished: set[int] = set()
        commits: dict[str, str | None] = {}
        selected: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {}
        seen: set[str] = set()
        page = 1
        done = False

        def version_of(run: dict[str, Any], artifacts: list[dict[str, Any]]) -> str:
            run_number = int(run["id"])
            if run_number in known:
                return known[run_number]
            commit = str(run["head_sha"])
            if commit not in commits:
                try:
                    payload = gh.get(
                        "/contents/"
                        + _encode(f".github/workflows/{workflow}")
                        + "?ref="
                        + urllib.parse.quote(commit, safe="")
                    )
                    content = base64.b64decode(payload.get("content") or "").decode("utf-8")
                    match = RUNTIME.search(content)
                    commits[commit] = match.group(1) if match else None
                except FileNotFoundError:
                    commits[commit] = None
            declared = commits[commit]
            if declared:
                return declared
            probe = work / f"probe-{run_number}"
            try:
                folder = _extract(gh, artifacts[0], probe)
                return _recorded_version(json.loads((folder / "run.json").read_text()))
            finally:
                shutil.rmtree(probe, ignore_errors=True)

        while not done:
            query = urllib.parse.urlencode({"branch": branch, "per_page": 100, "page": page})
            data = gh.get(
                f"/actions/workflows/{urllib.parse.quote(workflow, safe='')}/runs?{query}"
            )
            runs = data.get("workflow_runs") or []
            for run in sorted(runs, key=lambda item: int(item["id"]), reverse=True):
                run_number = int(run["id"])
                if previous is not None and run_number <= through and run_number not in pending:
                    if not pending or run_number < min(pending):
                        done = True
                        break
                    continue
                highest = max(highest, run_number)
                head_repo = (run.get("head_repository") or {}).get("full_name", "")
                if (
                    run.get("head_branch") != branch
                    or str(head_repo).casefold() != repository.casefold()
                    or run.get("event") not in ("workflow_dispatch", "push")
                ):
                    continue
                if run.get("status") != "completed":
                    unfinished.add(run_number)
                    continue
                if run.get("conclusion") not in ("success", "failure"):
                    continue
                artifacts = _artifacts(gh, run_number)
                available = [a for a in artifacts if not a.get("expired")]
                if not available:
                    continue
                version = version_of(run, available)
                if version in seen:
                    continue
                entry = existing.get(version) or {}
                if int(entry.get("workflow_run", 0)) >= run_number:
                    seen.add(version)
                    continue
                if previous is None and len(selected) >= min(2, keep):
                    done = True
                    break
                if len(available) != len(artifacts):
                    raise VersionedReportError(
                        f"Some results of workflow run {run_number} have expired; "
                        f"refusing to publish a partial report for {version}."
                    )
                selected[version] = (run, available)
                seen.add(version)
            if len(runs) < 100:
                break
            page += 1

        retained = set(retain_versions(set(existing) | set(selected), keep, protected))
        if previous is None and not selected:
            raise VersionedReportError(
                f"No completed default-branch run of {workflow_id} has saved results."
            )

        prepared: dict[str, tuple[Path, dict[str, Any]]] = {}
        skipped: dict[str, int | None] = {}
        for version, (run, artifacts) in selected.items():
            if version not in retained:
                if version not in existing:
                    # Use already available API metadata; do not download excluded
                    # workflow results merely to report their size.
                    sizes = [artifact.get("size_in_bytes") for artifact in artifacts]
                    size: int | None = None
                    if all(
                        isinstance(value, int) and not isinstance(value, bool) and value >= 0
                        for value in sizes
                    ):
                        size = sum(sizes)
                    skipped[version] = size
                continue
            run_number = int(run["id"])
            results = work / f"results-{run_number}"
            (results / "runs").mkdir(parents=True)

            def load(
                artifact: dict[str, Any],
                results: Path = results,
                run_number: int = run_number,
                version: str = version,
            ) -> None:
                match = ARTIFACT.fullmatch(str(artifact["name"]))
                assert match is not None
                run_id, revision = match.group(1), int(match.group(2))
                target = results / "runs" / run_id
                cached = rolling_runs.get(run_id)
                cached_dir = rolling / "runs" / run_id if rolling is not None else None
                reusable = (
                    cached is not None
                    and cached_dir is not None
                    and revision == 1
                    and cached_dir.is_dir()
                    and not any(p.name.endswith(".report-gz") for p in cached_dir.rglob("*"))
                )
                if reusable:
                    assert cached_dir is not None
                    _files(cached_dir)
                    shutil.copytree(cached_dir, target)
                else:
                    _extract(gh, artifact, results / "runs")
                manifest = json.loads((target / "run.json").read_text(encoding="utf-8"))
                if (
                    manifest.get("id") != run_id
                    or _workflow_run(manifest, repository) != run_number
                    or _recorded_version(manifest) != version
                ):
                    raise VersionedReportError(
                        f"Run {run_id} does not belong to workflow run {run_number} "
                        f"and version {version}."
                    )
                livingproof_results.verify_run(target)

            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(load, artifacts))
            livingproof_results.rebuild_index(results)
            viewer = work / f"viewer-{run_number}"
            try:
                assemble(results, viewer)
            except AssembleError as exc:
                raise VersionedReportError("\n".join([exc.reason, *exc.problems])) from exc
            shutil.rmtree(results)
            if rolling is not None:
                if not (viewer / "evaluators").exists() and (rolling / "evaluators").is_dir():
                    _files(rolling / "evaluators")
                    shutil.copytree(rolling / "evaluators", viewer / "evaluators")
                for folder in sorted((viewer / "runs").iterdir()):
                    saved = rolling / "run" / folder.name
                    if saved.is_dir():
                        _files(saved)
                        shutil.copytree(saved, viewer / "run" / folder.name, dirs_exist_ok=True)
            if compress:
                from .report_storage import compress_viewer

                compress_viewer(
                    viewer,
                    threshold=compress_above_bytes,
                    compress_trial_data=compress_trial_data,
                )
            prepared[version] = (
                viewer,
                {
                    "workflow_run": run_number,
                    "workflow_url": run.get("html_url")
                    or f"https://github.com/{repository}/actions/runs/{run_number}",
                },
            )

        state: dict[str, Any] = {"workflow": workflow_id, "through_run": highest}
        # Initial publication only backfills recent versions; remember unfinished
        # runs so that a later deployment still publishes them.
        if unfinished:
            state["pending_runs"] = sorted(unfinished)
        result = build_versioned(
            version="",
            output=output,
            keep=keep,
            previous_site=previous_site,
            previous_dir=previous_dir,
            compress=False,
            compress_rolling=rolling if compress_rolling else None,
            prepared=prepared,
            workflow_state=state,
            protect=sorted(protected),
            max_site_size_mb=max_site_size_mb,
            site_dir=site_dir,
            compress_above_bytes=compress_above_bytes,
            compress_trial_data=compress_trial_data,
        )
        for version in sorted(skipped, key=_version_key, reverse=True):
            size = skipped[version]
            if size is None:
                described = "size unknown"
                explanation = (
                    "size is unknown because the artifact metadata has no size; "
                    "saved workflow results were not downloaded or published; "
                )
            else:
                described = _format_size(size)
                explanation = (
                    "size is the compressed archive size of saved workflow results, "
                    "which were not downloaded or published; "
                )
            message = (
                f"Pruned version {version} ({described}): reason: --keep {keep} "
                f"retains only the newest {keep} unprotected versions; "
                + explanation
                + f"published reports: {_format_size(_tree_size(Path(output)))}."
            )
            print(message, file=sys.stderr)
            result["pruned"] = sorted(
                set(result["pruned"]) | {version}, key=_version_key, reverse=True
            )
            result.setdefault("pruning_details", []).append(
                {"version": version, "size_bytes": size, "reason": "keep", "message": message}
            )
        return result
