# SPDX-License-Identifier: Apache-2.0
"""Packaging ships the viewer from a fresh build, not the static files it found."""

import importlib.util
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

from livingproof_reporter.viewer import VIEWER_FILES

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
STYLE = ROOT / "viewer" / "style.css"
PROBE = b".packaging-freshness-probe{--probe:1}"
SPDX = b"// SPDX-License-Identifier: Apache-2.0\n"

# Skips without node locally, but fails in CI (see conftest.require_node).
pytestmark = pytest.mark.usefixtures("node")

SPEC = importlib.util.spec_from_file_location(
    "viewer_tarball", ROOT / "tools" / "viewer_tarball.py"
)
viewer_tarball = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(viewer_tarball)


def _require(name: str) -> str:
    found = shutil.which(name)
    if found is not None:
        return found
    message = f"{name} is needed to build the viewer before packaging"
    if os.environ.get("CI", "").lower() == "true":
        pytest.fail(f"{message}, and CI must not skip that build")
    pytest.skip(message)


def _run(args: list[str], *, env: dict[str, str] | None = None) -> None:
    completed = subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + "\n" + completed.stderr


def _static_files() -> dict[str, bytes]:
    return {name: (STATIC / name).read_bytes() for name in VIEWER_FILES}


def _wheel_static(wheel: Path) -> dict[str, bytes]:
    prefix = "livingproof_reporter/static/"
    files: dict[str, bytes] = {}
    with zipfile.ZipFile(wheel) as archive:
        for info in archive.infolist():
            if not info.filename.startswith(prefix) or info.filename.endswith("/"):
                continue
            name = info.filename.removeprefix(prefix)
            assert "/" not in name, info.filename
            files[name] = archive.read(info)
    return files


def _tarball_files(archive: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar.getmembers():
            extracted = tar.extractfile(member)
            assert extracted is not None, member.name
            files[member.name] = extracted.read()
    return files


def test_packaging_ships_a_fresh_viewer_build(tmp_path, release_version):
    """A stale static directory must not be what the wheel and tarball ship.

    The probe edits a viewer source that the committed static files do not
    contain. ``task viewer:build`` has to run before the wheel and the release
    tarball are built. If packaging packs the static files it found, neither
    artifact contains the probe.
    """
    _require("npm")
    task = _require("task")
    snapshot = _static_files()
    style = STYLE.read_bytes()
    assert PROBE not in style
    assert PROBE not in snapshot["style.css"]
    env = os.environ.copy()
    env.pop("VIEWER_OUT_DIR", None)
    try:
        STYLE.write_bytes(style + PROBE)
        _run([task, "viewer:build"], env=env)
        fresh = _static_files()
        assert PROBE in fresh["style.css"], "task viewer:build left the static viewer stale"
        assert fresh["style.css"] != snapshot["style.css"]
        assert fresh["run-files.js"].startswith(SPDX)
        for name in VIEWER_FILES - {"style.css"}:
            assert fresh[name] == snapshot[name]

        wheel_dir = tmp_path / "wheel"
        _run(
            [
                sys.executable,
                "-m",
                "build",
                "--wheel",
                "--no-isolation",
                "--outdir",
                str(wheel_dir),
            ]
        )
        wheels = sorted(wheel_dir.glob("livingproof_reporter-*.whl"))
        assert len(wheels) == 1, wheels
        packaged = _wheel_static(wheels[0])
        assert packaged == fresh, "the wheel does not contain the fresh viewer build"
        assert PROBE in packaged["style.css"]
        assert packaged["run-files.js"].startswith(SPDX)

        dist = tmp_path / "dist"
        dist.mkdir()
        (dist / viewer_tarball.wheel_name(release_version)).write_bytes(b"wheel")
        (dist / viewer_tarball.sdist_name(release_version)).write_bytes(b"sdist")
        _run(
            [
                sys.executable,
                str(ROOT / "tools" / "viewer_tarball.py"),
                "--version",
                release_version,
                "--tag",
                f"v{release_version}",
                "--dist-dir",
                str(dist),
            ],
            env=env,
        )
        archive = dist / viewer_tarball.archive_name(release_version)
        bundled = _tarball_files(archive)
        assert bundled == fresh, "the release tarball does not contain the fresh viewer build"
        assert PROBE in bundled["style.css"]
        assert bundled["run-files.js"].startswith(SPDX)
    finally:
        STYLE.write_bytes(style)
        for name, data in snapshot.items():
            (STATIC / name).write_bytes(data)
