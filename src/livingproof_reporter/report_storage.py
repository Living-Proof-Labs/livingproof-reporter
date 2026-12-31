# SPDX-License-Identifier: Apache-2.0
"""Store large JSON evidence compressed while the browser reads the original bytes."""

from __future__ import annotations

import gzip
import html
import json
import posixpath
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from importlib.resources import files as package_files
from pathlib import Path

from .versioned import VersionedReportError, _encode, _files

COMPRESS_AFTER = 32 * 1024
SUFFIX = ".report-gz"
MARKER = 'id="versioned-report-storage"'


def compression_pages(viewer: Path) -> list[Path]:
    pages = [viewer / "index.html"]
    if (viewer / "run").is_dir():
        pages.extend(sorted((viewer / "run").glob("*/index.html")))
    return pages


def compress_viewer(
    viewer: Path, before_apply: Callable[[dict[Path, int]], None] | None = None
) -> None:
    """Compress large JSON evidence in place. The viewer's index.json is unchanged."""
    viewer = Path(viewer)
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
        if before_apply is not None:
            before_apply({})
        return
    candidates = []
    for path in _files(runs):
        relative = path.relative_to(viewer)
        if len(relative.parts) < 3:
            continue
        if len(relative.parts) == 3 and relative.name == "run.json":
            continue
        if path.suffix == ".json" and path.stat().st_size >= COMPRESS_AFTER:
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
        if before_apply is not None:
            before_apply({})
        return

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
    for page, text_after in updated.items():
        page.write_text(text_after, encoding="utf-8")
    for relative_name in config:
        (viewer / relative_name).unlink()
