# SPDX-License-Identifier: Apache-2.0
"""Shared test fixtures."""

import os
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@lru_cache
def derived_version() -> str:
    """Stable X.Y.Z derived from this checkout's newest tag, not a pinned release."""
    described = subprocess.check_output(
        ["git", "describe", "--tags", "--abbrev=0"],
        cwd=ROOT,
        text=True,
    ).strip()
    match = re.fullmatch(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", described)
    if match is None:
        raise AssertionError(f"Newest tag is not a stable version: {described}")
    major, minor, patch = (int(part) for part in match.groups())
    return f"{major}.{minor}.{patch + 1}"


@pytest.fixture
def release_version() -> str:
    return derived_version()


def require_node(
    environ: Mapping[str, str] = os.environ,
    which: Callable[[str], str | None] = shutil.which,
) -> str:
    """Return the node executable; skip locally without it, but fail in CI (CI=true)."""
    node = which("node")
    if node is not None:
        return node
    message = "node is needed to run the viewer helpers"
    if environ.get("CI", "").lower() == "true":
        pytest.fail(f"{message}, and CI must not skip the viewer tests")
    pytest.skip(message)


@pytest.fixture
def node() -> str:
    return require_node()


def find_chrome() -> str | None:
    """Use the printable wrapper's native and Playwright browser discovery."""
    found = subprocess.run(
        [str(ROOT / "tools/printable/prerender.sh"), "--find-chrome"],
        capture_output=True,
        text=True,
        check=False,
    )
    return found.stdout.strip() if found.returncode == 0 else None
