# SPDX-License-Identifier: Apache-2.0
"""Loopback HTTP server serving the static viewer and a local results directory."""

from __future__ import annotations

import ipaddress
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import unquote, urlsplit

STATIC_DIR = Path(__file__).resolve().parent / "static"
VIEWER_FILES = frozenset({"index.html", "app.js", "run-files.js", "style.css"})
SCHEMA_URL_PATH = "run.schema.json"


def shipped_schema_path() -> Path:
    """Return the run.json schema file shipped in the installed livingproof-results package."""
    return Path(str(files("livingproof_results") / "schema" / "run.schema.json"))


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

    def __init__(self, *args, results_dir: Path, static_dir: Path = STATIC_DIR, **kwargs):
        self.results_dir = results_dir
        self.static_dir = static_dir
        super().__init__(*args, directory=str(results_dir), **kwargs)

    def translate_path(self, path: str) -> str:
        raw_path = unquote(urlsplit(path).path)
        rel = raw_path.lstrip("/")
        if rel == "":
            rel = "index.html"
        parts = [p for p in rel.split("/") if p != ""]
        if parts == [SCHEMA_URL_PATH]:
            return str(shipped_schema_path())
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

    if not shipped_schema_path().is_file():
        raise ReporterConfigError("The livingproof-results package does not ship its run schema.")

    handler = partial(
        ReporterRequestHandler,
        results_dir=resolved_results,
        static_dir=resolved_static,
    )
    return ThreadingHTTPServer((host, port), handler)
