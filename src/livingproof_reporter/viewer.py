# SPDX-License-Identifier: Apache-2.0
"""Static viewer files shipped inside the livingproof-reporter package.

The server and ``assemble`` both take the file set from here. ``assemble`` reads
the bytes through :func:`importlib.resources.files` so a wheel install, not a
checkout path, is the source.
"""

from __future__ import annotations

import importlib.resources

REVIEW_GUIDE_FILE = "review-instructions-v1.md"
VIEWER_FILES = frozenset(
    {
        "index.html",
        "app.js",
        "run-files.js",
        "style.css",
        "dm-sans-latin.woff2",
        REVIEW_GUIDE_FILE,
    }
)
SCHEMA_FILE = "run.schema.json"


def read_static_file(name: str) -> bytes:
    """Return one shipped viewer file from the installed package."""
    root = importlib.resources.files("livingproof_reporter") / "static"
    return (root / name).read_bytes()
