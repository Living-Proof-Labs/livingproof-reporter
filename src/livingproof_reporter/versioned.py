# SPDX-License-Identifier: Apache-2.0
"""Build versioned report directories, carry earlier versions forward, and prune old ones."""

from __future__ import annotations

import html
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import Any

FORMAT = "livingproof-versioned-reports/2"
DEFAULT_KEEP = 10
DEFAULT_MAX_SITE_SIZE_MB = 950
BYTES_PER_MB = 1_000_000
VERSION = re.compile(
    r"v?(?P<numbers>[0-9]+(?:\.[0-9]+)*)(?:-(?P<pre>[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*))?"
    r"(?:\+(?P<build>[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*))?"
)


class VersionedReportError(ValueError):
    """Versioned reports could not be prepared."""


def _version_key(version: str) -> tuple:
    match = VERSION.fullmatch(version) if isinstance(version, str) else None
    if not match:
        raise VersionedReportError(
            f"Invalid report version {version!r}. Use a numeric version such as 1.2.3 or v1.2.3."
        )
    numbers = [int(n) for n in match.group("numbers").split(".")]
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    pre = match.group("pre")
    pre_key = tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part)
        for part in (pre.split(".") if pre else [])
    )
    return (tuple(numbers), 0 if pre else 1, pre_key, version)


def _safe(relative: Any) -> str:
    if (
        not isinstance(relative, str)
        or not relative
        or PurePosixPath(relative).is_absolute()
        or "\\" in relative
        or any(part in ("", ".", "..") for part in relative.split("/"))
    ):
        raise VersionedReportError(f"Unsafe report file path: {relative!r}")
    return relative


def _encode(relative: str) -> str:
    return "/".join(urllib.parse.quote(part, safe="") for part in relative.split("/"))


class _Previous:
    """Read reports from a previously published site URL or a local previous reports directory."""

    def __init__(self, source: str, local_directory: bool):
        self.source = source
        self.local_directory = local_directory
        self.nonce = str(time.time_ns())
        parsed = urllib.parse.urlsplit(source)
        if not local_directory and parsed.scheme not in ("http", "https"):
            raise VersionedReportError(
                "--previous-site must be an http or https URL of the published site root."
            )
        if local_directory:
            root = Path(source)
            if root.is_symlink() or not root.is_dir():
                raise VersionedReportError(f"Previous reports directory does not exist: {source}")

    def read(self, relative: str) -> bytes | None:
        relative = _safe(relative)
        if self.local_directory:
            root = Path(self.source)
            path = root / relative
            current = root
            for part in relative.split("/"):
                current = current / part
                if current.is_symlink():
                    raise VersionedReportError(
                        f"Previous report contains a symbolic link: {current}"
                    )
            if not path.exists():
                return None
            if not path.is_file():
                raise VersionedReportError(f"Previous report path is not a file: {path}")
            return path.read_bytes()
        url = (
            f"{self.source.rstrip('/')}/reports/{_encode(relative)}?versioned-reports={self.nonce}"
        )
        request = urllib.request.Request(
            url, headers={"Cache-Control": "no-cache", "User-Agent": "livingproof-reporter"}
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise VersionedReportError(f"Could not read {url}: HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise VersionedReportError(f"Could not read {url}: {exc.reason}") from exc

    def required(self, relative: str) -> bytes:
        data = self.read(relative)
        if data is None:
            raise VersionedReportError(
                f"Previously published report file is missing: {relative}. "
                "Refusing to publish without an earlier retained report."
            )
        return data


def _files(root: Path) -> list[Path]:
    if root.is_symlink():
        raise VersionedReportError(f"Report directory is a symbolic link: {root}")
    result = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise VersionedReportError(f"Report contains a symbolic link: {path}")
        if path.is_file():
            result.append(path)
    return result


def _write_catalog(root: Path, value: Any) -> None:
    (root / "index.json").write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _catalog(previous: _Previous | None) -> dict[str, Any]:
    if previous is None:
        return {}
    data = previous.read("index.json")
    if data is None:
        return {}
    try:
        catalog = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VersionedReportError("Previous reports/index.json is not valid JSON.") from exc
    if (
        not isinstance(catalog, dict)
        or catalog.get("format") != FORMAT
        or not isinstance(catalog.get("versions"), dict)
    ):
        raise VersionedReportError(
            "Previous reports/index.json is not a versioned report catalog. "
            "Use a separate reports directory or migrate the existing catalog first."
        )
    for version in catalog["versions"]:
        _version_key(version)
    return catalog["versions"]


def _restore(previous: _Previous, version: str, target: Path) -> None:
    raw = previous.required(f"{version}/files.json")
    try:
        entries = json.loads(raw)["files"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise VersionedReportError(f"Version {version} has an invalid file list.") from exc
    if not isinstance(entries, dict) or "index.html" not in entries or "index.json" not in entries:
        raise VersionedReportError(f"Version {version} has an invalid file list.")

    def one(item: tuple[str, str]) -> None:
        relative, digest = item
        data = previous.required(f"{version}/{_safe(relative)}")
        if sha256(data).hexdigest() != digest:
            raise VersionedReportError(
                f"Previously published reports/{version}/{relative} failed its digest check."
            )
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(one, entries.items()))
    (target / "files.json").write_bytes(raw)


def _overlaps(a: Path, b: Path) -> bool:
    a, b = a.resolve(), b.resolve()
    return a == b or a.is_relative_to(b) or b.is_relative_to(a)


def protected_versions(values: Collection[str]) -> set[str]:
    if isinstance(values, str):
        raise VersionedReportError("--protect must be repeated once per version.")
    result = set()
    for value in values:
        version = value.strip()
        _version_key(version)
        result.add(version)
    return result


def retain_versions(candidates: Collection[str], keep: int, protect: Collection[str]) -> list[str]:
    """Keep protected versions plus the newest keep unprotected versions."""
    ordered = sorted(set(candidates), key=_version_key, reverse=True)
    unprotected = [name for name in ordered if name not in protect]
    kept = set(unprotected[:keep]) | (set(ordered) & set(protect))
    return [name for name in ordered if name in kept]


def validate_size_limit(value: float) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise VersionedReportError("--max-site-size-mb must be a positive number of megabytes.")


def _tree_size(root: Path, exclude: set[Path] | None = None) -> int:
    exclude = exclude or set()
    total = 0
    for directory, dirs, files in os.walk(root):
        base = Path(directory)
        dirs[:] = [name for name in dirs if (base / name).resolve() not in exclude]
        for name in files:
            total += (base / name).lstat().st_size
        for name in dirs:
            if (base / name).is_symlink():
                total += (base / name).lstat().st_size
    return total


def build_versioned(
    *,
    version: str,
    output: Path,
    results_dir: Path | None = None,
    viewer_dir: Path | None = None,
    keep: int = DEFAULT_KEEP,
    previous_site: str | None = None,
    previous_dir: Path | None = None,
    compress: bool = False,
    compress_rolling: Path | None = None,
    prepared: dict[str, tuple[Path, dict[str, Any]]] | None = None,
    workflow_state: dict[str, Any] | None = None,
    protect: Collection[str] = (),
    max_site_size_mb: float = DEFAULT_MAX_SITE_SIZE_MB,
    site_dir: Path | None = None,
    compress_above_bytes: int = 1_000_000,
    compress_trial_data: bool = False,
) -> dict[str, Any]:
    """Write OUTPUT/<version>/ and carry forward the newest earlier versions.

    The output contains only versioned reports, so a caller's rolling viewer is
    left unchanged. Pruned versions are not downloaded.
    """
    version = version.strip()
    output = Path(output).absolute()
    from .report_storage import validate_threshold

    validate_threshold(compress_above_bytes)
    protected = protected_versions(protect)
    validate_size_limit(max_site_size_mb)
    if site_dir is not None:
        site_root = Path(site_dir).absolute()
        if not site_root.is_dir():
            raise VersionedReportError(f"Site directory does not exist: {site_root}")
        if output.resolve() == site_root.resolve() or not output.resolve().is_relative_to(
            site_root.resolve()
        ):
            raise VersionedReportError(
                f"Output {output} must be inside the site directory {site_root}."
            )
    elif output.name == "reports":
        site_root = output.parent
    else:
        site_root = None
    if prepared is None and (results_dir is None) == (viewer_dir is None):
        raise VersionedReportError("Provide exactly one of --results-dir or --viewer-dir.")
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 1:
        raise VersionedReportError("--keep must be a positive integer, for example 10.")
    if previous_site and previous_dir:
        raise VersionedReportError("Provide only one of --previous-site or --previous-dir.")
    if output.is_symlink():
        raise VersionedReportError(f"Output is a symbolic link: {output}")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise VersionedReportError(
            f"Output {output} already exists and is not empty. Write versioned reports to a new directory."
        )
    nested = False
    if prepared is None:
        source = Path(results_dir if results_dir is not None else viewer_dir)  # type: ignore[arg-type]
        nested = (
            viewer_dir is not None
            and output.name == "reports"
            and output.parent.resolve() == source.resolve()
        )
        if not nested and _overlaps(output, source):
            raise VersionedReportError(
                "The input and versioned output directories must not overlap."
            )
        _version_key(version)
    else:
        if results_dir is not None or viewer_dir is not None:
            raise VersionedReportError("Prepared reports cannot be combined with another input.")
        for name, (source, _) in prepared.items():
            _version_key(name)
            if _overlaps(output, source):
                raise VersionedReportError(
                    "The input and versioned output directories must not overlap."
                )
    if compress_rolling is not None:
        from .report_storage import MARKER, compression_pages

        rolling = Path(compress_rolling)
        if not (rolling / "index.html").is_file() or not (rolling / "index.json").is_file():
            raise VersionedReportError(f"{rolling} is not an assembled report viewer.")
        _files(rolling)
        for page in compression_pages(rolling):
            text = page.read_text(encoding="utf-8")
            if MARKER in text:
                raise VersionedReportError(f"{page} already contains compressed report storage.")
            if '<meta charset="utf-8">' not in text and "<head>" not in text:
                raise VersionedReportError(f"Cannot add report storage support to {page}.")
        if (
            prepared is None
            and viewer_dir is not None
            and not nested
            and Path(viewer_dir).resolve() != rolling.resolve()
            and _overlaps(Path(viewer_dir), rolling)
        ):
            raise VersionedReportError("The rolling viewer overlaps the input viewer.")
        if output.resolve() == rolling.resolve():
            raise VersionedReportError("The rolling viewer and versioned output are the same.")

    previous = None
    if previous_site:
        previous = _Previous(previous_site, local_directory=False)
    elif previous_dir:
        if _overlaps(output, Path(previous_dir)):
            raise VersionedReportError(
                "The previous reports directory and output must not overlap."
            )
        previous = _Previous(str(previous_dir), local_directory=True)
    existing = _catalog(previous)

    new_names = set(prepared) if prepared is not None else {version}
    candidates = set(existing) | new_names
    if workflow_state is None and previous is not None:
        raw_catalog = previous.read("index.json")
        if raw_catalog is not None:
            old_catalog = json.loads(raw_catalog)
            workflow_state = {
                k: old_catalog[k]
                for k in ("workflow", "through_run", "pending_runs")
                if k in old_catalog
            }
    retained = retain_versions(candidates, keep, protected)
    missing_protected = sorted(protected - candidates, key=_version_key)
    if missing_protected:
        print(
            "Warning: protected versions are not published and were not restored: "
            + ", ".join(missing_protected),
            file=sys.stderr,
        )
    pruned = sorted(candidates - set(retained), key=_version_key, reverse=True)

    output.parent.mkdir(parents=True, exist_ok=True)
    # When the versioned directory is nested in the rolling viewer, stage it beside
    # that viewer so the staging files are never copied into the published report.
    staging_parent = output.parent.resolve().parent if nested else output.parent
    with tempfile.TemporaryDirectory(prefix=".versioned-reports-", dir=staging_parent) as tmp:
        staged = Path(tmp) / "reports"
        staged.mkdir()
        versions: dict[str, Any] = {}
        for name in retained:
            target = staged / name
            if name in new_names:
                if results_dir is not None:
                    from .assemble import AssembleError, assemble

                    try:
                        assemble(Path(results_dir), target)
                    except AssembleError as exc:
                        raise VersionedReportError("\n".join([exc.reason, *exc.problems])) from exc
                else:
                    viewer = Path(prepared[name][0] if prepared is not None else viewer_dir)  # type: ignore[arg-type,index]
                    if (
                        not (viewer / "index.html").is_file()
                        or not (viewer / "index.json").is_file()
                    ):
                        raise VersionedReportError(
                            f"{viewer} is not an assembled report viewer with index.html and index.json."
                        )
                    if nested:

                        def ignore(
                            directory: str, names: list[str], root: Path = viewer
                        ) -> set[str]:
                            if Path(directory).resolve() == root.resolve() and "reports" in names:
                                return {"reports"}
                            return set()

                        for child in viewer.iterdir():
                            if child.name == "reports":
                                continue
                            if child.is_symlink():
                                raise VersionedReportError(
                                    f"Report contains a symbolic link: {child}"
                                )
                            if child.is_dir():
                                _files(child)
                        shutil.copytree(viewer, target, ignore=ignore)
                    else:
                        _files(viewer)
                        shutil.copytree(viewer, target)
                    (target / "files.json").unlink(missing_ok=True)
                if compress:
                    from .report_storage import compress_viewer

                    compress_viewer(
                        target,
                        threshold=compress_above_bytes,
                        compress_trial_data=compress_trial_data,
                    )
                index = json.loads((target / "index.json").read_text(encoding="utf-8"))
                manifest = {
                    p.relative_to(target).as_posix(): sha256(p.read_bytes()).hexdigest()
                    for p in _files(target)
                }
                (target / "files.json").write_text(
                    json.dumps({"files": manifest}, separators=(",", ":"), sort_keys=True) + "\n",
                    encoding="utf-8",
                )
                versions[name] = {"count": len(index.get("runs", []))}
                if prepared is not None:
                    versions[name].update(prepared[name][1])
            else:
                assert previous is not None
                _restore(previous, name, target)
                versions[name] = existing[name]

        catalog: dict[str, Any] = {"format": FORMAT, "keep": keep, "versions": versions}
        if protected:
            catalog["protected"] = sorted(protected & set(retained), key=_version_key, reverse=True)
        if workflow_state:
            catalog.update(workflow_state)
        _write_catalog(staged, catalog)
        links = "".join(
            f'<li><a href="{html.escape(_encode(name), quote=True)}/index.html">'
            f"{html.escape(name)}</a></li>"
            for name in retained
        )
        (staged / "index.html").write_text(
            '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            "<title>Reports by version</title></head><body>"
            f"<h1>Reports by version</h1><ul>{links}</ul></body></html>\n",
            encoding="utf-8",
        )

        def check_size(changes: dict[Path, int] | None = None) -> None:
            size = _tree_size(staged)
            measured = output
            if site_root is not None:
                excluded = {Path(tmp).resolve(), output.resolve()}
                for directory, dirs, files in os.walk(site_root):
                    base = Path(directory)
                    dirs[:] = [d for d in dirs if (base / d).resolve() not in excluded]
                    for name in [*files, *dirs]:
                        path = base / name
                        if name in dirs and not path.is_symlink():
                            continue
                        length = path.lstat().st_size
                        if changes and path.resolve() in changes:
                            length = changes[path.resolve()]
                        size += length
                if changes:
                    for path, length in changes.items():
                        if path.is_relative_to(site_root.resolve()) and not path.exists():
                            size += length
                measured = site_root
            limit = int(max_site_size_mb * BYTES_PER_MB)
            if size > limit:
                raise VersionedReportError(
                    f"The assembled site {measured} would be {size / BYTES_PER_MB:.2f} MB "
                    f"({size} bytes), exceeding the limit of {max_site_size_mb:g} MB "
                    f"({limit} bytes) set by --max-site-size-mb. Nothing was published. "
                    "Reduce --keep, review protected versions, or compress evidence."
                )

        if compress_rolling is not None:
            from .report_storage import compress_viewer

            compress_viewer(
                Path(compress_rolling),
                before_apply=check_size,
                threshold=compress_above_bytes,
                compress_trial_data=compress_trial_data,
            )
        else:
            check_size()
        if output.exists():
            output.rmdir()
        staged.rename(output)
    return {"retained": retained, "pruned": pruned}
