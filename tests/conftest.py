# SPDX-License-Identifier: Apache-2.0
"""Shared test fixtures."""

import os
import shutil
from collections.abc import Callable, Mapping

import pytest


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
