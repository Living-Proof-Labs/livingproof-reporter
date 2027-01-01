# SPDX-License-Identifier: Apache-2.0
"""Build versioned report directories, carry earlier versions forward, and prune old ones."""

from __future__ import annotations

import email.utils
import html
import http.client
import json
import math
import os
import random
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import Any

FORMAT = "livingproof-versioned-reports/2"
DEFAULT_KEEP = 10
DEFAULT_MAX_SITE_SIZE_MB = 950
BYTES_PER_MB = 1_000_000
_TRANSIENT_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})
_READ_MAX_ATTEMPTS = 5
_READ_BASE_DELAY_SECONDS = 0.5
_READ_MAX_RETRY_AFTER_SECONDS = 60.0
_RATE_LIMIT_MAX_ATTEMPTS = 6
_RATE_LIMIT_BASE_DELAY_SECONDS = 2.0
_RESTORE_WORKERS = 8
_RATE_LIMITED_WORKERS = 2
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


_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]+")


def _sanitize_log_text(value: Any, *, limit: int = 120) -> str:
    cleaned = _CONTROL_CHARS.sub(" ", str(value))
    text = " ".join(cleaned.split())
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text


def _parse_retry_after_details(
    headers: Any, *, now: datetime | None = None
) -> tuple[str | None, float | None, bool]:
    if headers is None:
        return None, None, False
    raw = headers.get("Retry-After")
    if raw is None:
        return None, None, False
    value = str(raw).strip()
    if not value:
        return None, None, False
    display = _sanitize_log_text(value, limit=80)
    try:
        seconds = float(value)
    except ValueError:
        seconds = None
    if seconds is not None:
        if not math.isfinite(seconds):
            return display, None, False
        capped = seconds > _READ_MAX_RETRY_AFTER_SECONDS
        return display, max(0.0, min(seconds, _READ_MAX_RETRY_AFTER_SECONDS)), capped
    try:
        target = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError, OverflowError):
        return display, None, False
    if target.tzinfo is None:
        target = target.replace(tzinfo=UTC)
    current = datetime.now(UTC) if now is None else now
    delta = (target - current).total_seconds()
    capped = delta > _READ_MAX_RETRY_AFTER_SECONDS
    return display, max(0.0, min(delta, _READ_MAX_RETRY_AFTER_SECONDS)), capped


def _parse_retry_after(headers: Any, *, now: datetime | None = None) -> float | None:
    return _parse_retry_after_details(headers, now=now)[1]


def _format_retry_after(raw: str | None, parsed: float | None, capped: bool) -> str:
    if raw is None:
        return "no Retry-After"
    if parsed is None:
        return f"Retry-After: {raw}, unrecognized"
    if capped:
        return f"Retry-After: {raw}, capped at {_READ_MAX_RETRY_AFTER_SECONDS:g}s"
    return f"Retry-After: {raw}"


def _retry_delay(attempt: int, retry_after: float | None = None) -> float:
    base = _READ_BASE_DELAY_SECONDS * (2 ** (attempt - 1))
    jittered = base * (0.5 + 0.5 * random.random())
    if retry_after is not None:
        return min(_READ_MAX_RETRY_AFTER_SECONDS, max(retry_after, jittered))
    return jittered


def _rate_limit_delay(attempt: int, retry_after: float | None = None) -> float:
    # A missing, unparsable or zero Retry-After uses the exponential cooldown.
    if retry_after is not None and retry_after > 0:
        return min(_READ_MAX_RETRY_AFTER_SECONDS, retry_after)
    base = min(_READ_MAX_RETRY_AFTER_SECONDS, _RATE_LIMIT_BASE_DELAY_SECONDS * (2 ** (attempt - 1)))
    return base * (0.5 + 0.5 * random.random())


class _HeadUnavailable(Exception):
    pass


class _Previous:
    """Read reports from a previously published site URL or a local previous reports directory."""

    def __init__(self, source: str, local_directory: bool):
        self.source = source
        self.local_directory = local_directory
        self.nonce = str(time.time_ns())
        self._condition = threading.Condition()
        self._log_lock = threading.Lock()
        self._active = 0
        self._limit = _RESTORE_WORKERS
        self._cooldown_until = 0.0
        parsed = urllib.parse.urlsplit(source)
        if not local_directory and parsed.scheme not in ("http", "https"):
            raise VersionedReportError(
                "--previous-site must be an http or https URL of the published site root."
            )
        if local_directory:
            root = Path(source)
            if root.is_symlink() or not root.is_dir():
                raise VersionedReportError(f"Previous reports directory does not exist: {source}")

    def _log(self, message: str) -> None:
        with self._log_lock:
            print(message, file=sys.stderr, flush=True)

    def _begin_request(self) -> None:
        # All workers reading this site share the concurrency limit and any
        # cooldown requested by a rate-limit response.
        while True:
            with self._condition:
                while self._active >= self._limit:
                    self._condition.wait()
                remaining = self._cooldown_until - time.monotonic()
                if remaining <= 0:
                    self._active += 1
                    return
            time.sleep(remaining)

    def _end_request(self) -> None:
        with self._condition:
            self._active -= 1
            self._condition.notify_all()

    def _rate_limited(self, delay: float) -> bool:
        with self._condition:
            reduced = self._limit > _RATE_LIMITED_WORKERS
            self._limit = _RATE_LIMITED_WORKERS
            self._cooldown_until = max(self._cooldown_until, time.monotonic() + delay)
            return reduced

    def read(self, relative: str, *, head: bool = False) -> bytes | None:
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
            return str(path.stat().st_size).encode() if head else path.read_bytes()
        url = (
            f"{self.source.rstrip('/')}/reports/{_encode(relative)}?versioned-reports={self.nonce}"
        )
        method = "HEAD" if head else "GET"
        label = f"{method} reports/{_sanitize_log_text(relative, limit=240)}"
        attempt = 0
        while True:
            attempt += 1
            request = urllib.request.Request(
                url,
                headers={"Cache-Control": "no-cache", "User-Agent": "livingproof-reporter"},
                method=method,
            )
            delay = 0.0
            pending_log: str | None = None
            self._begin_request()
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    if head:
                        length = response.headers.get("Content-Length", "")
                        encoding = response.headers.get("Content-Encoding", "").lower()
                        if length.isdigit() and encoding in ("", "identity"):
                            if attempt > 1:
                                self._log(f"Recovered {label} on attempt {attempt}.")
                            return length.encode()
                        raise _HeadUnavailable
                    body = response.read()
                    if attempt > 1:
                        self._log(f"Recovered {label} on attempt {attempt}.")
                    return body
            except urllib.error.HTTPError as exc:
                headers = exc.headers
                code = exc.code
                exc.close()
                if code == 404:
                    return None
                if head and code in (405, 501):
                    raise _HeadUnavailable from exc
                if code == 429:
                    raw_retry, retry_after, capped = _parse_retry_after_details(headers)
                    retry_note = _format_retry_after(raw_retry, retry_after, capped)
                    if attempt >= _RATE_LIMIT_MAX_ATTEMPTS:
                        self._log(
                            f"Failed {label} (attempt {attempt}/{_RATE_LIMIT_MAX_ATTEMPTS}): "
                            f"HTTP 429 ({retry_note}); giving up."
                        )
                        raise VersionedReportError(
                            f"Could not read {url}: HTTP 429 (rate limited; "
                            f"gave up after {attempt} attempts)"
                        ) from exc
                    delay = _rate_limit_delay(attempt, retry_after)
                    reduced = self._rate_limited(delay)
                    concurrency_note = (
                        f"shared cooldown; concurrency reduced from {_RESTORE_WORKERS} "
                        f"to {_RATE_LIMITED_WORKERS}"
                        if reduced
                        else f"shared cooldown; concurrency {_RATE_LIMITED_WORKERS}"
                    )
                    pending_log = (
                        f"Retrying {label} (attempt {attempt}/{_RATE_LIMIT_MAX_ATTEMPTS}): "
                        f"HTTP 429 ({retry_note}); waiting {delay:.2f}s ({concurrency_note})."
                    )
                elif code in _TRANSIENT_HTTP_STATUSES and attempt < _READ_MAX_ATTEMPTS:
                    raw_retry, retry_after, capped = _parse_retry_after_details(headers)
                    retry_note = _format_retry_after(raw_retry, retry_after, capped)
                    delay = _retry_delay(attempt, retry_after)
                    pending_log = (
                        f"Retrying {label} (attempt {attempt}/{_READ_MAX_ATTEMPTS}): "
                        f"HTTP {code} ({retry_note}); waiting {delay:.2f}s."
                    )
                else:
                    if code in _TRANSIENT_HTTP_STATUSES:
                        raw_retry, retry_after, capped = _parse_retry_after_details(headers)
                        retry_note = _format_retry_after(raw_retry, retry_after, capped)
                        self._log(
                            f"Failed {label} (attempt {attempt}/{_READ_MAX_ATTEMPTS}): "
                            f"HTTP {code} ({retry_note}); giving up."
                        )
                    raise VersionedReportError(f"Could not read {url}: HTTP {code}") from exc
            except urllib.error.URLError as exc:
                reason = (
                    _sanitize_log_text(exc.reason)
                    or type(exc.reason if isinstance(exc.reason, BaseException) else exc).__name__
                )
                if attempt >= _READ_MAX_ATTEMPTS:
                    self._log(
                        f"Failed {label} (attempt {attempt}/{_READ_MAX_ATTEMPTS}): "
                        f"{reason}; giving up."
                    )
                    raise VersionedReportError(f"Could not read {url}: {exc.reason}") from exc
                delay = _retry_delay(attempt)
                pending_log = (
                    f"Retrying {label} (attempt {attempt}/{_READ_MAX_ATTEMPTS}): "
                    f"{reason}; waiting {delay:.2f}s."
                )
            except (http.client.HTTPException, OSError) as exc:
                reason = _sanitize_log_text(exc) or type(exc).__name__
                if attempt >= _READ_MAX_ATTEMPTS:
                    self._log(
                        f"Failed {label} (attempt {attempt}/{_READ_MAX_ATTEMPTS}): "
                        f"{reason}; giving up."
                    )
                    raise VersionedReportError(f"Could not read {url}: {exc}") from exc
                delay = _retry_delay(attempt)
                pending_log = (
                    f"Retrying {label} (attempt {attempt}/{_READ_MAX_ATTEMPTS}): "
                    f"{reason}; waiting {delay:.2f}s."
                )
            finally:
                self._end_request()
            if pending_log is not None:
                self._log(pending_log)
            time.sleep(delay)

    def file_size(self, relative: str) -> int:
        try:
            data = self.read(relative, head=True)
        except _HeadUnavailable:
            return len(self.required(relative))
        if data is None:
            raise VersionedReportError(
                f"Previously published report file is missing: {relative}. "
                "Cannot determine the size of the pruned version. Nothing was published."
            )
        return int(data)

    def version_size(self, version: str) -> int:
        raw = self.required(f"{version}/files.json")
        try:
            entries = json.loads(raw)["files"]
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise VersionedReportError(f"Version {version} has an invalid file list.") from exc
        if not isinstance(entries, dict):
            raise VersionedReportError(f"Version {version} has an invalid file list.")
        names = [f"{version}/{_safe(name)}" for name in entries]
        with ThreadPoolExecutor(max_workers=_RESTORE_WORKERS) as pool:
            return len(raw) + sum(pool.map(self.file_size, names))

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

    stopped = threading.Event()

    def one(item: tuple[str, str]) -> None:
        if stopped.is_set():
            return
        try:
            restore(item)
        except BaseException:
            stopped.set()
            raise

    def restore(item: tuple[str, str]) -> None:
        relative, digest = item
        data = previous.required(f"{version}/{_safe(relative)}")
        if sha256(data).hexdigest() != digest:
            raise VersionedReportError(
                f"Previously published reports/{version}/{relative} failed its digest check."
            )
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    with ThreadPoolExecutor(max_workers=_RESTORE_WORKERS) as pool:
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
    """Keep protected versions plus at most keep newest unprotected versions."""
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


def _write_version_pages(
    staged: Path,
    retained: list[str],
    versions: dict[str, Any],
    keep: int,
    protected: set[str],
    workflow_state: dict[str, Any] | None,
    pruned_for_size: list[dict[str, Any]],
) -> None:
    # Record sizes so a later publication can report a pruned version's size
    # without reading that version again.
    sized_versions: dict[str, Any] = {}
    for name, info in versions.items():
        if isinstance(info, dict) and (staged / name).is_dir():
            sized_versions[name] = {**info, "size_bytes": _tree_size(staged / name)}
        else:
            sized_versions[name] = info
    catalog: dict[str, Any] = {"format": FORMAT, "keep": keep, "versions": sized_versions}
    if protected:
        catalog["protected"] = sorted(protected & set(retained), key=_version_key, reverse=True)
    if pruned_for_size:
        catalog["pruned_for_size"] = pruned_for_size
    if workflow_state:
        catalog.update(workflow_state)
    _write_catalog(staged, catalog)

    stylesheet = ""
    for name in retained:
        if (staged / name / "style.css").is_file():
            href = html.escape(_encode(name), quote=True)
            stylesheet = f'<link rel="stylesheet" href="{href}/style.css">'
            break
    rows = []
    for name in retained:
        href = html.escape(_encode(name), quote=True)
        label = html.escape(name)
        status = []
        if name == retained[0]:
            status.append("Latest")
        if name in protected:
            status.append("Protected")
        info = versions.get(name) or {}
        count = info.get("count")
        runs = str(count) if isinstance(count, int) else "—"
        rows.append(
            f'<tr><th scope="row"><a href="{href}/index.html">{label}</a></th>'
            f"<td>{runs}</td><td>{html.escape(', '.join(status)) or '—'}</td></tr>"
        )
    if rows:
        content = (
            '<table class="meta-table"><thead><tr><th scope="col">Version</th>'
            '<th scope="col">Runs</th><th scope="col">Status</th></tr></thead>'
            f"<tbody>{''.join(rows)}</tbody></table>"
        )
    else:
        content = "<p>No report versions have been published.</p>"
    (staged / "index.html").write_text(
        '<!doctype html>\n<html lang="en" class="lp-font"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Reports by version</title>{stylesheet}"
        "<style>.report{margin-block:1.5rem 2rem}"
        ".version-list h2{margin-top:0}.version-list a{font-weight:600}"
        ".version-list th,.version-list td{text-align:left}</style>"
        '</head><body><header class="page-header"><div class="page-header-inner">'
        '<div class="page-header-top"><p class="eyebrow">Living Proof Labs</p></div>'
        "<h1>Reports by version</h1>"
        '<p class="subtitle">Open the published report for a specific version.</p>'
        '</div></header><main class="report"><section class="card version-list">'
        f"<h2>Published versions</h2>{content}</section></main></body></html>\n",
        encoding="utf-8",
    )


def _format_size(size: int) -> str:
    return f"{size / BYTES_PER_MB:.2f} MB, {size} bytes"


def _remove_staged(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        for directory, _, _ in os.walk(path):
            os.chmod(directory, 0o755)
        shutil.rmtree(path)


def build_versioned(
    *,
    output: Path,
    version: str = "",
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
    preserve_previous: bool = False,
) -> dict[str, Any]:
    """Write OUTPUT/<version>/ and carry forward the newest earlier versions.

    When preserve_previous is True, carry forward previously published versions
    and regenerate index.html, index.json, and 404.html without publishing a
    new version.

    The output contains only versioned reports, so a caller's rolling viewer is
    left unchanged. Pruned versions are not downloaded.
    """
    raw_version = version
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
    if preserve_previous:
        if raw_version:
            raise VersionedReportError("--preserve-previous cannot be combined with --version.")
        if (
            prepared is not None
            or results_dir is not None
            or viewer_dir is not None
            or workflow_state is not None
        ):
            raise VersionedReportError(
                "--preserve-previous cannot be combined with --results-dir, "
                "--viewer-dir, workflow mode, or workflow state."
            )
        if compress or compress_trial_data or compress_rolling is not None:
            raise VersionedReportError(
                "--preserve-previous cannot be combined with compression options."
            )
        if not previous_site and not previous_dir:
            raise VersionedReportError(
                "--preserve-previous requires --previous-site or --previous-dir."
            )
    elif prepared is None and (results_dir is None) == (viewer_dir is None):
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
    if preserve_previous:
        pass
    elif prepared is None:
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

    if preserve_previous:
        new_names: set[str] = set()
    elif prepared is not None:
        new_names = set(prepared)
    else:
        new_names = {version}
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
    keep_pruned: list[dict[str, Any]] = []
    for name in pruned:
        info = existing.get(name)
        recorded = info.get("size_bytes") if isinstance(info, dict) else None
        if isinstance(recorded, int) and not isinstance(recorded, bool) and recorded >= 0:
            pruned_size = recorded
        else:
            assert previous is not None
            try:
                pruned_size = previous.version_size(name)
            except (VersionedReportError, OSError) as exc:
                pruned_size = None
                keep_pruned.append(
                    {
                        "version": name,
                        "size_bytes": None,
                        "unknown_size_reason": str(exc),
                    }
                )
                continue
        keep_pruned.append({"version": name, "size_bytes": pruned_size})

    output.parent.mkdir(parents=True, exist_ok=True)
    # Stage beside the output so only the output's parent needs to be writable.
    # Nested copies exclude the staging directory and the site-level 404 page.
    staging_parent = output.parent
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
                            if Path(directory).resolve() == root.resolve():
                                excluded = {"reports", Path(tmp).name}
                                page = root / "404.html"
                                if (
                                    page.is_file()
                                    and not page.is_symlink()
                                    and "<!-- livingproof-versioned-reports-404:begin -->"
                                    in page.read_text(encoding="utf-8", errors="replace")
                                ):
                                    excluded.add("404.html")
                                return excluded.intersection(names)
                            return set()

                        nested_excluded = ignore(
                            str(viewer), [child.name for child in viewer.iterdir()]
                        )
                        for child in viewer.iterdir():
                            if child.name in nested_excluded:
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

        pruned_for_size: list[dict[str, Any]] = []
        size_before = 0

        def write_pages() -> None:
            _write_version_pages(
                staged, retained, versions, keep, protected, workflow_state, pruned_for_size
            )

        write_pages()
        error_page = None
        if site_root is not None:
            from .not_found import prepare_not_found

            site_prefix = urllib.parse.urlsplit(previous_site).path if previous_site else ""
            error_page = prepare_not_found(site_root, output, site_prefix=site_prefix)

        def measure_size(changes: dict[Path, int] | None = None) -> tuple[int, Path]:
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
                assert error_page is not None
                old_error_page = site_root / "404.html"
                if old_error_page.exists():
                    size -= old_error_page.lstat().st_size
                size += len(error_page)
                measured = site_root
            return size, measured

        def check_size(changes: dict[Path, int] | None = None) -> None:
            nonlocal size_before
            size, measured = measure_size(changes)
            size_before = size
            limit = int(max_site_size_mb * BYTES_PER_MB)
            if size > limit and retained:
                newest = max(retained, key=_version_key)
                required = set(protected) | {newest}
                optional = [name for name in retained if name not in required]
                if optional:
                    initial = list(retained)
                    # Remove optional versions to staging, then retain the longest
                    # contiguous sequence of newest versions that fits.
                    parked = Path(tmp) / "parked"
                    parked.mkdir()

                    def select(chosen: list[str]) -> None:
                        chosen_set = set(chosen)
                        for name in initial:
                            source = staged / name
                            target = parked / name
                            if name in chosen_set and target.exists():
                                target.rename(source)
                            elif name not in chosen_set and source.exists():
                                source.rename(target)
                        retained[:] = chosen
                        for name in initial:
                            if name in chosen_set:
                                versions[name] = original_versions[name]
                            else:
                                versions.pop(name, None)
                        excluded = [name for name in initial if name not in chosen_set]
                        pruned_for_size[:] = [
                            {"version": name, "size_bytes": original_sizes[name]}
                            for name in excluded
                        ]
                        write_pages()

                    original_versions = dict(versions)
                    original_sizes = {name: _tree_size(staged / name) for name in optional}
                    chosen = [name for name in initial if name in required]
                    select(chosen)
                    if measure_size(changes)[0] <= limit:
                        for name in optional:
                            attempt = [item for item in initial if item in set(chosen) | {name}]
                            select(attempt)
                            if measure_size(changes)[0] > limit:
                                select(chosen)
                                break
                            chosen = attempt
                    for name in initial:
                        if name not in retained:
                            _remove_staged(parked / name)
            size, measured = measure_size(changes)
            if size > limit:
                required_text = ", ".join(retained) if retained else "none"
                raise VersionedReportError(
                    f"The assembled site {measured} would be {size / BYTES_PER_MB:.2f} MB "
                    f"({size} bytes), exceeding the limit of {max_site_size_mb:g} MB "
                    f"({limit} bytes) set by --max-site-size-mb. Nothing was published. "
                    f"The protected versions and newest version ({required_text}), together "
                    "with the rest of the site, must fit within the limit. "
                    "Review protected versions or compress evidence."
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
        if site_root is not None and error_page is not None:
            (site_root / "404.html").write_bytes(error_page)
        final_size = _tree_size(output if site_root is None else site_root)
        if site_root is not None:
            # The staging directory is still present but no longer contains reports.
            final_size = final_size - _tree_size(Path(tmp))
    pruned = sorted(candidates - set(retained), key=_version_key, reverse=True)
    limit = int(max_site_size_mb * BYTES_PER_MB)
    details: list[dict[str, Any]] = []
    for item in keep_pruned:
        if item["size_bytes"] is None:
            reason = " ".join(item["unknown_size_reason"].split())
            described = f"size unknown: {reason}"
        else:
            described = _format_size(item["size_bytes"])
        details.append(
            {
                "version": item["version"],
                "size_bytes": item["size_bytes"],
                "reason": "keep",
                "message": (
                    f"Pruned version {item['version']} ({described}): "
                    f"reason: --keep {keep} retains only the newest {keep} unprotected "
                    f"versions; site with restored versions: {_format_size(size_before)}; "
                    f"published site: {_format_size(final_size)}."
                ),
            }
        )
    for item in pruned_for_size:
        details.append(
            {
                **item,
                "reason": "max-site-size-mb",
                "message": (
                    f"Pruned version {item['version']} ({item['size_bytes']} bytes) to keep "
                    f"the assembled site within --max-site-size-mb {max_site_size_mb:g} MB. "
                    f"Reason: site size limit; version size: {_format_size(item['size_bytes'])}; "
                    f"site before pruning: {_format_size(size_before)}; "
                    f"site after pruning: {_format_size(final_size)}; "
                    f"limit: {_format_size(limit)}."
                ),
            }
        )
    for item in details:
        print(item["message"], file=sys.stderr)
    return {
        "retained": retained,
        "pruned": pruned,
        "pruned_for_size": pruned_for_size,
        "pruning_details": details,
    }
