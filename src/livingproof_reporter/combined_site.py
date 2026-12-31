# SPDX-License-Identifier: Apache-2.0
"""Enforce the site size limit after overlays and previews have been added."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import Any

from .versioned import (
    BYTES_PER_MB,
    DEFAULT_KEEP,
    DEFAULT_MAX_SITE_SIZE_MB,
    FORMAT,
    VersionedReportError,
    _files,
    _format_size,
    _remove_staged,
    _tree_size,
    _version_key,
    _write_version_pages,
    validate_size_limit,
)


def _overlay_viewers(root: Path) -> list[Path]:
    found: list[Path] = []
    if not root.is_dir():
        return found
    for directory, dirs, files in os.walk(root):
        base = Path(directory)
        dirs[:] = sorted(d for d in dirs if not (base / d).is_symlink())
        if "index.html" in files and "index.json" in files and (base / "runs").is_dir():
            found.append(base)
            dirs[:] = []
    return found


def enforce_combined_size(
    site_dir: Path,
    *,
    overlays: tuple[str, ...] = ("scenarios",),
    max_site_size_mb: float = DEFAULT_MAX_SITE_SIZE_MB,
    compress_trial_data: bool = False,
) -> list[dict[str, Any]]:
    """Prune older report versions until the combined site fits, logging each one."""
    validate_size_limit(max_site_size_mb)
    site = Path(site_dir).absolute()
    if site.is_symlink() or not site.is_dir():
        raise VersionedReportError(f"Combined site directory does not exist or is unsafe: {site}")
    for overlay in overlays:
        pure = PurePosixPath(overlay)
        if (
            not overlay
            or pure.is_absolute()
            or ".." in pure.parts
            or "\\" in overlay
            or pure.parts == ()
            or pure.parts[0].lower() in ("reports", "pr")
        ):
            raise VersionedReportError(f"Invalid overlay directory: {overlay!r}")
    limit = int(max_site_size_mb * BYTES_PER_MB)
    before = _tree_size(site)
    reports = site / "reports"
    catalog_path = reports / "index.json"
    if before <= limit:
        print(
            f"Combined site: {_format_size(before)}; limit: {_format_size(limit)}. "
            "No versions pruned by the overlay size guard."
        )
        return []

    overlay_size = sum(_tree_size(site / o) for o in overlays if (site / o).is_dir())
    reason = (
        f"combined site including /{', /'.join(overlays)} overlay "
        f"({_format_size(overlay_size)}) exceeds --max-site-size-mb {max_site_size_mb:g} MB"
    )

    def cannot_fit(size: int, required: list[str]) -> VersionedReportError:
        return VersionedReportError(
            f"The combined site would be {_format_size(size)}, exceeding the limit of "
            f"{_format_size(limit)}. Reason: {reason}. "
            f"Required versions: {', '.join(required) or 'none'}. Nothing was published."
        )

    if reports.is_symlink() or catalog_path.is_symlink():
        raise VersionedReportError("Combined site reports directory or catalog is a symbolic link.")
    if not catalog_path.is_file():
        raise cannot_fit(before, [])
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VersionedReportError("Combined site reports/index.json is not valid JSON.") from exc
    if (
        not isinstance(catalog, dict)
        or catalog.get("format") != FORMAT
        or not isinstance(catalog.get("versions"), dict)
    ):
        raise cannot_fit(before, [])

    versions: dict[str, Any] = {
        name: dict(info) if isinstance(info, dict) else info
        for name, info in catalog["versions"].items()
    }
    initial = sorted(versions, key=_version_key, reverse=True)
    for name in initial:
        _version_key(name)
        if name in ("", ".", "..") or "/" in name or "\\" in name:
            raise VersionedReportError(f"Unsafe report version: {name!r}")
        if not (reports / name).is_dir() or (reports / name).is_symlink():
            raise VersionedReportError(f"Missing or unsafe report version directory: {name}")
    protected = set(catalog.get("protected") or [])
    keep = catalog.get("keep", DEFAULT_KEEP)
    extra = {
        key: value
        for key, value in catalog.items()
        if key not in ("format", "keep", "versions", "protected", "pruned_for_size")
    }
    earlier = list(catalog.get("pruned_for_size") or [])
    original_pages = {
        path: path.read_bytes() for path in (catalog_path, reports / "index.html") if path.is_file()
    }
    compression_logs: list[str] = []

    with tempfile.TemporaryDirectory(prefix=".combined-site-", dir=site.parent) as tmp_name:
        tmp = Path(tmp_name)
        backups: list[tuple[Path, Path]] = []
        parked: dict[str, Path] = {}

        def restore_directory(path: Path, backup: Path) -> None:
            if path.exists():
                _remove_staged(path)
            backup.rename(path)

        try:
            if compress_trial_data:
                from .report_storage import MARKER, compress_viewer

                candidates: list[Path] = []
                for overlay in overlays:
                    candidates += _overlay_viewers(site / overlay)
                pr = site / "pr"
                if pr.is_dir() and not pr.is_symlink():
                    for preview in sorted(pr.iterdir()):
                        if preview.is_dir() and not preview.is_symlink():
                            for overlay in overlays:
                                candidates += _overlay_viewers(preview / overlay)
                # Preserve carried-forward reports unless compressing overlays is insufficient.
                candidates += [reports / name for name in reversed(initial)]
                for number, viewer in enumerate(candidates):
                    if _tree_size(site) <= limit:
                        break
                    page = viewer / "index.html"
                    if (
                        not page.is_file()
                        or (viewer / "evidence-manifest.json").exists()
                        or MARKER in page.read_text(encoding="utf-8", errors="replace")
                    ):
                        continue
                    backup = tmp / f"backup-{number}"
                    shutil.copytree(viewer, backup)
                    backups.append((viewer, backup))
                    old = _tree_size(viewer)
                    compress_viewer(viewer, compress_trial_data=True)
                    if viewer.parent == reports and viewer.name in versions:
                        manifest = {
                            p.relative_to(viewer).as_posix(): sha256(p.read_bytes()).hexdigest()
                            for p in _files(viewer)
                            if p != viewer / "files.json"
                        }
                        (viewer / "files.json").write_text(
                            json.dumps({"files": manifest}, separators=(",", ":"), sort_keys=True)
                            + "\n",
                            encoding="utf-8",
                        )
                        if isinstance(versions[viewer.name], dict):
                            versions[viewer.name]["size_bytes"] = _tree_size(viewer)
                    new = _tree_size(viewer)
                    compression_logs.append(
                        f"Compressed {viewer.relative_to(site).as_posix()}/ for the overlay "
                        f"size guard: {_format_size(old)} before, {_format_size(new)} after."
                    )

            def write(chosen: list[str], removed: list[dict[str, Any]]) -> None:
                for name in initial:
                    source = reports / name
                    target = tmp / "parked" / name
                    if name in chosen and name in parked:
                        parked.pop(name).rename(source)
                    elif name not in chosen and name not in parked:
                        target.parent.mkdir(exist_ok=True)
                        source.rename(target)
                        parked[name] = target
                _write_version_pages(
                    reports,
                    chosen,
                    {name: versions[name] for name in chosen},
                    keep,
                    protected,
                    extra,
                    earlier + removed,
                )

            chosen = list(initial)
            removed: list[dict[str, Any]] = []
            required = set(protected) | ({initial[0]} if initial else set())
            if _tree_size(site) > limit and initial:
                sizes = {name: _tree_size(reports / name) for name in initial}
                optional = [name for name in initial if name not in required]
                for name in reversed(optional):
                    chosen.remove(name)
                removed = [{"version": name, "size_bytes": sizes[name]} for name in optional]
                write(chosen, removed)
                if _tree_size(site) <= limit:
                    chosen = [name for name in initial if name in required]
                    for name in optional:
                        trial = [item for item in initial if item in set(chosen) | {name}]
                        write(
                            trial,
                            [
                                {"version": item, "size_bytes": sizes[item]}
                                for item in initial
                                if item not in trial
                            ],
                        )
                        if _tree_size(site) > limit:
                            break
                        chosen = trial
                removed = [
                    {"version": name, "size_bytes": sizes[name]}
                    for name in initial
                    if name not in chosen
                ]
                write(chosen, removed)
            elif backups:
                write(chosen, removed)

            after = _tree_size(site)
            if after > limit:
                raise cannot_fit(after, chosen)
        except BaseException:
            # Restore every change so a failed guard does not leave a partial site.
            for name, target in parked.items():
                if target.exists():
                    target.rename(reports / name)
            for viewer, backup in reversed(backups):
                if backup.exists():
                    restore_directory(viewer, backup)
            for path, data in original_pages.items():
                path.write_bytes(data)
            for directory, _, _ in os.walk(tmp):
                os.chmod(directory, 0o755)
            raise

        details = [
            {
                **item,
                "reason": "overlay-size-guard",
                "message": (
                    f"Pruned version {item['version']} ({_format_size(item['size_bytes'])}): "
                    f"reason: overlay size guard; {reason}; "
                    f"site before pruning: {_format_size(before)}; "
                    f"site after pruning: {_format_size(after)}; "
                    f"limit: {_format_size(limit)}."
                ),
            }
            for item in removed
        ]
        for directory, _, _ in os.walk(tmp):
            os.chmod(directory, 0o755)

    for line in compression_logs:
        print(line, file=sys.stderr)
    for item in details:
        print(item["message"], file=sys.stderr)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and details:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(
                "### Overlay size guard\n\n"
                + "".join(f"- {item['message']}\n" for item in details)
                + "\n"
            )
    print(
        f"Combined site: {_format_size(after)}; limit: {_format_size(limit)}.",
    )
    return details
