# SPDX-License-Identifier: Apache-2.0
"""The shipped static files are the Vite build of viewer/, not a second hand-written copy."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from livingproof_reporter.viewer import VIEWER_FILES

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"

# Skips without node locally, but fails in CI (see conftest.require_node).
pytestmark = pytest.mark.usefixtures("node")


def test_shipped_static_files_match_the_vite_build(tmp_path):
    npm = shutil.which("npm")
    if npm is None:
        message = "npm is needed to build the viewer"
        if os.environ.get("CI", "").lower() == "true":
            pytest.fail(f"{message}, and CI must not skip that build")
        pytest.skip(message)

    out = tmp_path / "viewer-out"
    done = subprocess.run(
        [npm, "run", "build"],
        cwd=ROOT / "viewer",
        env={**os.environ, "VIEWER_OUT_DIR": str(out)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + "\n" + done.stderr

    built = {path.name: path.read_bytes() for path in out.iterdir() if path.is_file()}
    shipped = {path.name: path.read_bytes() for path in STATIC.iterdir() if path.is_file()}
    assert set(built) == set(shipped) == set(VIEWER_FILES)
    assert built == shipped
    assert built["run-files.js"].startswith(
        b"// SPDX-License-Identifier: Apache-2.0\n"
        b"/* Built from viewer/src/run-files.ts. Edit that file, then run task viewer:build. */\n"
    )
