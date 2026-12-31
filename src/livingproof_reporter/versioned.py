# SPDX-License-Identifier: Apache-2.0
"""Build versioned report directories, carry earlier versions forward, and prune old ones."""

from __future__ import annotations

import html
import json
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import Any

FORMAT = "livingproof-versioned-reports/2"
DEFAULT_KEEP = 10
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


def build_versioned(
    *,
    version: str,
    output: Path,
    results_dir: Path | None = None,
    viewer_dir: Path | None = None,
    keep: int = DEFAULT_KEEP,
    previous_site: str | None = None,
    previous_dir: Path | None = None,
) -> dict[str, Any]:
    """Write OUTPUT/<version>/ and carry forward the newest earlier versions.

    The output contains only versioned reports, so a caller's rolling viewer is
    left unchanged. Pruned versions are not downloaded.
    """
    version = version.strip()
    output = Path(output).absolute()
    if (results_dir is None) == (viewer_dir is None):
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
    source = Path(results_dir if results_dir is not None else viewer_dir)  # type: ignore[arg-type]
    if _overlaps(output, source):
        raise VersionedReportError("The input and versioned output directories must not overlap.")
    _version_key(version)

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

    candidates = set(existing)
    if version:
        candidates.add(version)
    retained = sorted(candidates, key=_version_key, reverse=True)[:keep]
    pruned = sorted(candidates - set(retained), key=_version_key, reverse=True)

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".versioned-reports-", dir=output.parent) as tmp:
        staged = Path(tmp) / "reports"
        staged.mkdir()
        versions: dict[str, Any] = {}
        for name in retained:
            target = staged / name
            if name == version:
                if results_dir is not None:
                    from .assemble import AssembleError, assemble

                    try:
                        assemble(Path(results_dir), target)
                    except AssembleError as exc:
                        raise VersionedReportError("\n".join([exc.reason, *exc.problems])) from exc
                else:
                    viewer = Path(viewer_dir)  # type: ignore[arg-type]
                    if (
                        not (viewer / "index.html").is_file()
                        or not (viewer / "index.json").is_file()
                    ):
                        raise VersionedReportError(
                            f"{viewer} is not an assembled report viewer with index.html and index.json."
                        )
                    _files(viewer)
                    shutil.copytree(viewer, target)
                    (target / "files.json").unlink(missing_ok=True)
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
            else:
                assert previous is not None
                _restore(previous, name, target)
                versions[name] = existing[name]

        catalog = {"format": FORMAT, "keep": keep, "versions": versions}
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
        if output.exists():
            output.rmdir()
        staged.rename(output)
    return {"retained": retained, "pruned": pruned}
