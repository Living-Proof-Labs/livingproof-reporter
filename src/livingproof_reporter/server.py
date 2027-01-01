# SPDX-License-Identifier: Apache-2.0
"""Loopback HTTP server serving the static viewer and a local results directory."""

from __future__ import annotations

import ipaddress
import json
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import livingproof_results
from livingproof_results import schema_text

from .assemble import INDEX_FILE, RUNS_DIR
from .viewer import SCHEMA_FILE, VIEWER_FILES
from .views import ViewError, build_views, is_view_path, mark_views, stored_evaluator_ids

STATIC_DIR = Path(__file__).resolve().parent / "static"
SCHEMA_URL_PATH = SCHEMA_FILE
RUN_FILE = "run.json"


class ReporterConfigError(ValueError):
    """Raised when server configuration is invalid."""


def is_loopback_host(host: str) -> bool:
    """Return True only for explicit loopback hostnames or IP addresses."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _safe_child(root: Path, rel_parts: list[str]) -> Path | None:
    if any(part in ("", ".", "..") or "\\" in part for part in rel_parts):
        return None
    resolved_root = root.resolve()
    candidate = (resolved_root / Path(*rel_parts)).resolve()
    if not candidate.is_relative_to(resolved_root):
        return None
    if not candidate.is_file():
        return None
    return candidate


class ReporterRequestHandler(SimpleHTTPRequestHandler):
    """Serve static viewer assets alongside JSON files from results_dir."""

    def __init__(
        self,
        *args,
        results_dir: Path,
        schema: bytes,
        static_dir: Path = STATIC_DIR,
        view_files: dict[str, bytes] | None = None,
        **kwargs,
    ):
        self.view_files = view_files or {}
        self.results_dir = results_dir
        self.static_dir = static_dir
        self.schema = schema
        super().__init__(*args, directory=str(results_dir), **kwargs)

    def _is_schema_request(self) -> bool:
        parts = [p for p in unquote(urlsplit(self.path).path).split("/") if p != ""]
        return parts == [SCHEMA_URL_PATH]

    def _view_request(self) -> tuple[bool, bytes | None]:
        """Whether the path is one only installed views answer, and the bytes if it is served."""
        parts = [p for p in unquote(urlsplit(self.path).path).split("/") if p != ""]
        if not is_view_path(parts):
            return False, None
        return True, self.view_files.get("/".join(parts))

    def _send_bytes(self, body: bytes, content_type: str, include_body: bool) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if include_body:
            self.wfile.write(body)

    def _serve_special(self, include_body: bool) -> bool:
        parts = [p for p in unquote(urlsplit(self.path).path).split("/") if p != ""]
        if not self.view_files and (not parts or parts == ["index.html"]):
            page = _safe_child(self.static_dir, ["index.html"])
            if page is not None:
                self._send_bytes(
                    mark_views(page.read_bytes(), False), "text/html; charset=utf-8", include_body
                )
                return True
        if self._is_schema_request():
            self._send_bytes(self.schema, "application/json", include_body)
            return True
        # Views come from installed packages only. A results folder's own
        # evaluators/views.json or evaluators/<id>/view/ files are never served.
        claimed, body = self._view_request()
        if not claimed:
            return False
        if body is None:
            self.send_error(HTTPStatus.NOT_FOUND)
        else:
            name = urlsplit(self.path).path
            kind = self.guess_type(unquote(name))
            self._send_bytes(body, kind, include_body)
        return True

    def do_GET(self) -> None:
        if not self._serve_special(include_body=True):
            super().do_GET()

    def do_HEAD(self) -> None:
        if not self._serve_special(include_body=False):
            super().do_HEAD()

    def translate_path(self, path: str) -> str:
        raw_path = unquote(urlsplit(path).path)
        rel = raw_path.lstrip("/")
        if rel == "":
            rel = "index.html"
        parts = [p for p in rel.split("/") if p != ""]
        if len(parts) == 1 and parts[0] in VIEWER_FILES:
            viewer_file = _safe_child(self.static_dir, parts)
            if viewer_file is not None:
                return str(viewer_file)
        result_file = _safe_child(self.results_dir, parts)
        if result_file is not None:
            return str(result_file)
        return str(self.results_dir / "__missing__")

    def end_headers(self) -> None:
        if urlsplit(self.path).path.endswith(".json"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args) -> None:
        return

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        if code == HTTPStatus.NOT_FOUND:
            super().send_error(code, "Not found")
        else:
            super().send_error(code, message, explain)


def _listed_run_ids(results_dir: Path) -> list[str]:
    """Return unique run ids listed in ``index.json`` that exist safely under ``runs/``."""
    index_file = results_dir / INDEX_FILE
    if _is_symlink(index_file) or not index_file.is_file():
        return []
    index_path = _safe_child(results_dir, [INDEX_FILE])
    if index_path is None:
        return []
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(index, dict):
        return []
    entries = index.get("runs")
    if not isinstance(entries, list):
        return []
    runs_dir = results_dir / RUNS_DIR
    if _is_symlink(runs_dir) or not runs_dir.is_dir():
        return []
    try:
        available = set(livingproof_results.run_ids(results_dir))
    except OSError:
        return []
    listed: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        run_id = entry.get("id")
        if not isinstance(run_id, str) or run_id in seen or run_id not in available:
            continue
        run_dir = runs_dir / run_id
        run_file = run_dir / RUN_FILE
        if (
            _is_symlink(run_dir)
            or not run_dir.is_dir()
            or _is_symlink(run_file)
            or not run_file.is_file()
            or _safe_child(results_dir, [RUNS_DIR, run_id, RUN_FILE]) is None
        ):
            continue
        seen.add(run_id)
        listed.append(run_id)
    return listed


def _is_symlink(path: Path) -> bool:
    try:
        return path.is_symlink()
    except OSError:
        return True


def create_server(
    results_dir: Path,
    host: str = "127.0.0.1",
    port: int = 8000,
    static_dir: Path = STATIC_DIR,
) -> ThreadingHTTPServer:
    """Create a loopback ThreadingHTTPServer for the viewer and results_dir."""
    if not is_loopback_host(host):
        raise ReporterConfigError(
            f"Refusing non-loopback host {host!r}; use 127.0.0.1, ::1, or localhost."
        )
    resolved_results = results_dir.resolve()
    if not resolved_results.is_dir():
        raise ReporterConfigError(f"Results directory does not exist: {results_dir}")
    resolved_static = static_dir.resolve()
    if not (resolved_static / "index.html").is_file():
        raise ReporterConfigError(f"Static viewer assets missing in {resolved_static}")

    # The schema comes from livingproof-results' public API, never from its file layout.
    try:
        schema = schema_text().encode("utf-8")
    except OSError as exc:
        raise ReporterConfigError(
            f"The livingproof-results package does not ship its run schema: {exc}"
        ) from exc

    # Views of installed evaluators that the runs listed in index.json store, read once at start.
    try:
        listed = _listed_run_ids(resolved_results)
    except OSError:
        listed = []
    stored: set[str] = set()
    for run_id in listed:
        try:
            stored.update(stored_evaluator_ids(resolved_results, (run_id,)))
        except (OSError, ValueError, KeyError):
            continue
    try:
        view_files = build_views(stored)
    except ViewError as exc:
        raise ReporterConfigError(f"Refusing an evaluator view: {exc}") from exc

    handler = partial(
        ReporterRequestHandler,
        results_dir=resolved_results,
        schema=schema,
        static_dir=resolved_static,
        view_files=view_files,
    )
    return ThreadingHTTPServer((host, port), handler)
