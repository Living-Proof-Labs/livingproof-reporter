# SPDX-License-Identifier: Apache-2.0
"""Store large JSON evidence compressed while the browser reads the original bytes."""

from __future__ import annotations

import gzip
import html
import json
import posixpath
import urllib.parse
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from html.parser import HTMLParser
from importlib.resources import files as package_files
from pathlib import Path

from .versioned import VersionedReportError, _encode, _files

COMPRESS_AFTER = 1_000_000
MANIFEST = "evidence-manifest.json"
MANIFEST_FORMAT = "livingproof-report-evidence/1"
PUBLIC_ROLES = {
    "evaluator-result",
    "result",
    "trial",
    "trial-summary",
    "summary",
}
SUFFIX = ".report-gz"
MARKER = 'id="versioned-report-storage"'


def compression_pages(viewer: Path) -> list[Path]:
    pages = [viewer / "index.html"]
    if (viewer / "run").is_dir():
        pages.extend(sorted((viewer / "run").glob("*/index.html")))
    return pages


def validate_threshold(value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise VersionedReportError("--compress-above-bytes must be a non-negative integer.")


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in ("href", "src") and value:
                self.links.append(value)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)


def _public_files(viewer: Path, direct_only: bool = False) -> set[str]:
    """Files that plain HTTP clients read at their original names."""
    public: set[str] = set()
    index = json.loads((viewer / "index.json").read_text(encoding="utf-8"))
    for value in _strings(index):
        normalized = posixpath.normpath(urllib.parse.unquote(value.split("#", 1)[0]))
        if normalized.startswith("runs/"):
            public.add(normalized)
            public.add(value)

    for page in sorted(viewer.rglob("*.html")):
        relative = page.relative_to(viewer)
        if relative.parts[0] == "runs":
            continue
        parser = _Links()
        parser.feed(page.read_text(encoding="utf-8"))
        for link in parser.links:
            parsed = urllib.parse.urlsplit(link)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            path = urllib.parse.unquote(parsed.path)
            if path.startswith("/"):
                # An absolute site path may include a deployment prefix.
                marker = path.find("/runs/")
                if marker >= 0:
                    public.add(posixpath.normpath(path[marker + 1 :]))
                continue
            normalized = posixpath.normpath(posixpath.join(relative.parent.as_posix(), path))
            public.add(normalized)

    runs = viewer / "runs"
    if direct_only:
        return public
    for run in sorted(p for p in runs.iterdir() if p.is_dir()):
        manifest_path = run / "run.json"
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for artifact in manifest.get("artifacts") or []:
                if isinstance(artifact, dict) and artifact.get("role") in PUBLIC_ROLES:
                    path = artifact.get("path")
                    if isinstance(path, str):
                        public.add((run.relative_to(viewer) / path).as_posix())
    return public


def _artifact_paths(viewer: Path, roles: set[str]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    runs = viewer / "runs"
    for run in sorted(p for p in runs.iterdir() if p.is_dir()):
        manifest_path = run / "run.json"
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for artifact in manifest.get("artifacts") or []:
                if isinstance(artifact, dict) and (not roles or artifact.get("role") in roles):
                    path = artifact.get("path")
                    if isinstance(path, str):
                        result[(run.relative_to(viewer) / path).as_posix()] = artifact
    return result


def _summary_or_result(relative: Path) -> bool:
    name = relative.name.lower()
    parts = relative.parts[2:]
    if name in ("run.json", "result.json", "trial.json", "summary.json") or "summary" in name:
        return True
    if name.endswith(("-result.json", "_result.json", ".result.json")):
        return True
    return len(parts) >= 2 and parts[0] == "evidence-manifest" and parts[1] == "trials"


def _is_trial_data(relative: Path, artifacts: dict[str, dict]) -> bool:
    name = relative.name.lower()
    parts = relative.parts[2:]
    role = artifacts.get(relative.as_posix(), {}).get("role")
    if (
        name in ("run.json", "result.json", "summary.json")
        or "summary" in name
        or name.endswith(("-result.json", "_result.json", ".result.json"))
        or role in PUBLIC_ROLES - {"trial"}
    ):
        return False
    return (
        role == "trial"
        or name == "trial.json"
        or (len(parts) >= 2 and parts[0] == "evidence-manifest" and parts[1] == "trials")
    )


def compress_viewer(
    viewer: Path,
    before_apply: Callable[[dict[Path, int]], None] | None = None,
    threshold: int = COMPRESS_AFTER,
    compress_trial_data: bool = False,
) -> None:
    """Compress large JSON evidence in place. The viewer's index.json is unchanged."""
    validate_threshold(threshold)
    viewer = Path(viewer)
    manifest_path = viewer / MANIFEST
    if manifest_path.exists():
        raise VersionedReportError(f"{manifest_path} already exists.")
    pages = compression_pages(viewer)
    texts: dict[Path, str] = {}
    for page in pages:
        text = page.read_text(encoding="utf-8")
        if MARKER in text:
            raise VersionedReportError(f"{page} already contains compressed report storage.")
        if '<meta charset="utf-8">' not in text and "<head>" not in text:
            raise VersionedReportError(f"Cannot add report storage support to {page}.")
        texts[page] = text

    runs = viewer / "runs"
    if not runs.is_dir():
        evidence = (
            json.dumps(
                {"format": MANIFEST_FORMAT, "threshold_bytes": threshold, "files": {}},
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
        if before_apply is not None:
            before_apply({manifest_path.resolve(): len(evidence)})
        manifest_path.write_bytes(evidence)
        return
    candidates = []
    public = _public_files(viewer)
    artifacts = _artifact_paths(viewer, set())
    direct = _public_files(viewer, direct_only=True) if compress_trial_data else set()
    for path in _files(runs):
        relative = path.relative_to(viewer)
        if len(relative.parts) < 3:
            continue
        if len(relative.parts) == 3 and relative.name == "run.json":
            continue
        include = not _summary_or_result(relative) and relative.as_posix() not in public
        if compress_trial_data and _is_trial_data(relative, artifacts):
            include = relative.as_posix() not in direct
        if path.suffix == ".json" and path.stat().st_size > threshold and include:
            stored = path.with_name(path.name + SUFFIX)
            if stored.exists():
                raise VersionedReportError(f"Compressed report file already exists: {stored}")
            candidates.append(path)

    def pack(path: Path) -> tuple[str, list] | None:
        data = path.read_bytes()
        packed = gzip.compress(data, compresslevel=6, mtime=0)
        if len(packed) >= len(data):
            return None
        stored = path.with_name(path.name + SUFFIX)
        stored.write_bytes(packed)
        return (
            path.relative_to(viewer).as_posix(),
            [_encode(stored.relative_to(viewer).as_posix()), True],
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        config = dict(item for item in pool.map(pack, candidates) if item is not None)
    if not config:
        evidence = (
            json.dumps(
                {"format": MANIFEST_FORMAT, "threshold_bytes": threshold, "files": {}},
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
        if before_apply is not None:
            before_apply({manifest_path.resolve(): len(evidence)})
        manifest_path.write_bytes(evidence)
        return

    entries = {}
    for relative_name in sorted(config):
        path = viewer / relative_name
        stored = path.with_name(path.name + SUFFIX)
        original = path.read_bytes()
        stored_bytes = stored.read_bytes()
        media_type = artifacts.get(relative_name, {}).get("media_type")
        entries[relative_name] = {
            "path": relative_name,
            "stored": _encode(stored.relative_to(viewer).as_posix()),
            "encoding": "gzip",
            "content_type": (
                media_type if isinstance(media_type, str) and media_type else "application/json"
            ),
            "sha256": sha256(original).hexdigest(),
            "size_bytes": len(original),
            "stored_sha256": sha256(stored_bytes).hexdigest(),
            "stored_size_bytes": len(stored_bytes),
        }
    evidence = (
        json.dumps(
            {"format": MANIFEST_FORMAT, "threshold_bytes": threshold, "files": entries},
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")

    script = (
        package_files("livingproof_reporter")
        .joinpath("report_storage.js")
        .read_text(encoding="utf-8")
    )
    payload = json.dumps(config, separators=(",", ":"), sort_keys=True).replace("<", "\\u003c")
    updated: dict[Path, str] = {}
    for page, text in texts.items():
        parent = page.parent.relative_to(viewer).as_posix()
        relative = posixpath.relpath(".", parent)
        relative = "./" if relative == "." else relative.rstrip("/") + "/"
        block = (
            '<script type="application/json" id="versioned-report-storage">'
            + payload
            + '</script>\n<script data-root="'
            + html.escape(relative, quote=True)
            + '">\n'
            + script
            + "\n</script>\n"
        )
        marker = '<meta charset="utf-8">' if '<meta charset="utf-8">' in text else "<head>"
        updated[page] = text.replace(marker, marker + "\n" + block, 1)
    if before_apply is not None:
        changes: dict[Path, int] = {}
        for page, text_after in updated.items():
            changes[page.resolve()] = len(text_after.encode("utf-8"))
        changes[manifest_path.resolve()] = len(evidence)
        for relative_name in config:
            path = viewer / relative_name
            stored = path.with_name(path.name + SUFFIX)
            changes[path.resolve()] = 0
            changes[stored.resolve()] = stored.stat().st_size
        try:
            before_apply(changes)
        except BaseException:
            for relative_name in config:
                path = viewer / relative_name
                path.with_name(path.name + SUFFIX).unlink(missing_ok=True)
            raise
    manifest_path.write_bytes(evidence)
    for page, text_after in updated.items():
        page.write_text(text_after, encoding="utf-8")
    for relative_name in config:
        (viewer / relative_name).unlink()
