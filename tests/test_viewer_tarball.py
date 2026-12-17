# SPDX-License-Identifier: Apache-2.0
"""Release tarball of the static viewer, its checksum, and the workflow that publishes it."""

import gzip
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
PYPI_WORKFLOW = ROOT / ".github" / "workflows" / "publish-pypi.yml"
SPEC = importlib.util.spec_from_file_location(
    "viewer_tarball", ROOT / "tools" / "viewer_tarball.py"
)
viewer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(viewer)


def write_stubs(dist: Path, version: str) -> None:
    dist.mkdir(parents=True, exist_ok=True)
    (dist / viewer.wheel_name(version)).write_bytes(b"wheel-bytes")
    (dist / viewer.sdist_name(version)).write_bytes(b"sdist-bytes")


def run_tool(
    dist: Path,
    version: str,
    static: Path | None = None,
    env: dict[str, str] | None = None,
) -> Path:
    command = [
        sys.executable,
        str(ROOT / "tools" / "viewer_tarball.py"),
        "--version",
        version,
        "--tag",
        f"v{version}",
        "--dist-dir",
        str(dist),
    ]
    if static is not None:
        command.extend(["--static-dir", str(static)])
    if env is None:
        env = os.environ.copy()
        env.pop("SOURCE_DATE_EPOCH", None)
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return dist / viewer.archive_name(version)


def directory_files(static: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for path in static.iterdir():
        assert not path.name.startswith("."), path.name
        assert path.is_file() and not path.is_symlink(), path.name
        files[path.name] = path.read_bytes()
    return files


def extract_files(archive: Path, dest: Path) -> dict[str, bytes]:
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        assert members, archive
        for member in members:
            assert member.isreg(), member.name
            assert not member.issym() and not member.islnk(), member.name
            assert member.name == Path(member.name).name
            assert not member.name.startswith(".")
            assert "__pycache__" not in member.name
            assert "/" not in member.name and "\\" not in member.name
        tar.extractall(dest, filter="data")
    found: dict[str, bytes] = {}
    for path in dest.rglob("*"):
        assert path.is_file() and not path.is_symlink(), path
        assert path.parent == dest, path
        found[path.name] = path.read_bytes()
    assert set(found) == {member.name for member in members}
    return found


def wheel_static_files(wheel: Path) -> dict[str, bytes]:
    prefix = "livingproof_reporter/static/"
    files: dict[str, bytes] = {}
    with zipfile.ZipFile(wheel) as archive:
        for info in archive.infolist():
            if not info.filename.startswith(prefix) or info.filename.endswith("/"):
                continue
            relative = info.filename.removeprefix(prefix)
            assert "/" not in relative, info.filename
            files[relative] = archive.read(info)
    assert files, wheel
    return files


@pytest.fixture(scope="module")
def packaged_static_files(tmp_path_factory):
    out = tmp_path_factory.mktemp("wheel")
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--wheel",
            "--no-isolation",
            "--outdir",
            str(out),
            str(ROOT),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    wheels = sorted(out.glob("livingproof_reporter-*.whl"))
    assert len(wheels) == 1, wheels
    return wheel_static_files(wheels[0])


def workflow_text() -> str:
    return RELEASE_WORKFLOW.read_text(encoding="utf-8")


def job_body(text: str, name: str) -> str:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line == f"  {name}:":
            start = index
            break
    assert start is not None, name
    end = len(lines)
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if line.startswith("  ") and not line.startswith("   ") and line.endswith(":"):
            end = index
            break
    return "\n".join(lines[start:end])


def step_body(job: str, name: str) -> str:
    lines = job.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == f"- name: {name}":
            start = index
            break
    assert start is not None, name
    end = len(lines)
    for index in range(start + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith(("- name:", "- id:", "- uses:")):
            end = index
            break
    return "\n".join(lines[start:end])


def run_scripts(job: str) -> list[str]:
    lines = job.splitlines()
    scripts: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.strip() != "run: |":
            index += 1
            continue
        indent = len(line) - len(line.lstrip(" "))
        index += 1
        body: list[str] = []
        while index < len(lines):
            current = lines[index]
            if current.strip() and (len(current) - len(current.lstrip(" "))) <= indent:
                break
            body.append(current)
            index += 1
        scripts.append("\n".join(body))
    return scripts


def publish_asset_patterns(text: str) -> list[str]:
    lines = job_body(text, "publish").splitlines()
    patterns: list[str] = []
    capturing = False
    indent = 0
    for line in lines:
        if not capturing:
            if line.strip() == "assets: |":
                capturing = True
            continue
        if not line.strip():
            break
        current = len(line) - len(line.lstrip(" "))
        if indent == 0:
            indent = current
        if current < indent:
            break
        patterns.append(line.strip())
    assert patterns, "publish job has no asset patterns"
    return patterns


def test_archive_name_carries_the_derived_release_version(release_version):
    recovered = viewer.version_from_wheel_name(viewer.wheel_name(release_version))
    assert recovered == release_version
    archive = viewer.archive_name(recovered)
    assert archive == f"livingproof-reporter-viewer-{recovered}.tar.gz"
    assert viewer.sdist_name(recovered) == f"livingproof_reporter-{recovered}.tar.gz"
    assert archive != viewer.sdist_name(recovered)


def test_sha256sums_lists_the_viewer_tarball_once(tmp_path, release_version):
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    archive = run_tool(dist, release_version)
    rows: list[tuple[str, str]] = []
    for line in (dist / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, separator, name = line.partition("  ")
        assert separator == "  ", line
        assert re.fullmatch(r"[0-9a-f]{64}", digest), line
        rows.append((digest, name))
    names = [name for _, name in rows]
    assert names == viewer.checksum_names(release_version)
    viewer_rows = [row for row in rows if row[1] == archive.name]
    assert viewer_rows == [(hashlib.sha256(archive.read_bytes()).hexdigest(), archive.name)]
    assert viewer.sdist_name(release_version) in names
    assert archive.name != viewer.sdist_name(release_version)
    checked = subprocess.run(
        ["sha256sum", "--strict", "-c", "SHA256SUMS"],
        cwd=dist,
        capture_output=True,
        text=True,
        check=False,
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    patterns = publish_asset_patterns(workflow_text())
    assert any(Path(f"dist/{archive.name}").match(pattern) for pattern in patterns)


def test_release_package_job_calls_viewer_tarball_tool():
    step = step_body(
        job_body(workflow_text(), "package"),
        "Add the viewer tarball and seal the release assets",
    )
    assert "VERSION: ${{ needs.release.outputs.version }}" in step
    assert "TAG: ${{ needs.release.outputs.git-tag }}" in step
    scripts = run_scripts(step)
    assert len(scripts) == 1
    script = scripts[0]
    assert "tools/viewer_tarball.py" in script
    assert '--version "$VERSION"' in script
    assert '--tag "$TAG"' in script
    assert "needs.release.outputs." not in script
    assert 'test "$BUILT_VERSION" = "$VERSION"' in script
    assert "uv build" not in script
    assert "sha256sum --strict -c -" in script
    assert "> SHA256SUMS" not in script
    assert " tar " not in script


def test_release_publish_assets_cover_the_viewer_tarball(release_version):
    publish = job_body(workflow_text(), "publish")
    assert "sha256sum --strict -c SHA256SUMS" in publish
    assert "Verify wheel, source, and viewer tarball checksums" in publish
    patterns = publish_asset_patterns(workflow_text())
    archive = f"dist/{viewer.archive_name(release_version)}"
    sdist = f"dist/{viewer.sdist_name(release_version)}"
    wheel = f"dist/{viewer.wheel_name(release_version)}"
    assert archive != sdist
    assert any(Path(archive).match(pattern) for pattern in patterns), patterns
    assert any(Path(sdist).match(pattern) for pattern in patterns), patterns
    assert any(Path(wheel).match(pattern) for pattern in patterns), patterns
    assert any(Path("dist/SHA256SUMS").match(pattern) for pattern in patterns), patterns


def test_pypi_tar_pattern_selects_the_sdist_not_the_viewer(release_version):
    text = PYPI_WORKFLOW.read_text(encoding="utf-8")
    patterns = re.findall(r'--pattern "([^"]+\.tar\.gz)"', text)
    assert patterns
    expanded = [pattern.replace("${VERSION}", release_version) for pattern in patterns]
    sdist = viewer.sdist_name(release_version)
    archive = viewer.archive_name(release_version)
    assert any(Path(sdist).match(pattern) for pattern in expanded), expanded
    assert not any(Path(archive).match(pattern) for pattern in expanded), expanded


def test_tarball_paths_match_the_static_package(tmp_path, release_version, packaged_static_files):
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    archive = run_tool(dist, release_version)
    extracted = extract_files(archive, tmp_path / "out")
    source = directory_files(STATIC)
    assert set(extracted) == set(source) == set(packaged_static_files)
    assert {"index.html", "app.js", "run-files.js", "style.css"} <= set(extracted)


def test_tarball_bytes_match_the_static_package(tmp_path, release_version, packaged_static_files):
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    archive = run_tool(dist, release_version)
    extracted = extract_files(archive, tmp_path / "out")
    source = directory_files(STATIC)
    assert extracted == source == packaged_static_files


def copy_static(dest: Path, mtime: int) -> None:
    dest.mkdir(parents=True)
    for path in STATIC.iterdir():
        target = dest / path.name
        target.write_bytes(path.read_bytes())
        os.utime(target, (mtime, mtime))


def test_tarball_bytes_do_not_depend_on_source_mtime(tmp_path, release_version):
    env = os.environ.copy()
    env["SOURCE_DATE_EPOCH"] = "1700000000"
    first_root = tmp_path / "one"
    second_root = tmp_path / "two"
    copy_static(first_root / "static", 1_111_111_111)
    copy_static(second_root / "static", 1_666_666_666)
    write_stubs(first_root / "dist", release_version)
    write_stubs(second_root / "dist", release_version)
    first = run_tool(first_root / "dist", release_version, first_root / "static", env)
    second = run_tool(second_root / "dist", release_version, second_root / "static", env)
    assert first.read_bytes() == second.read_bytes()


def test_tarball_metadata_is_normalized(tmp_path, release_version):
    env = os.environ.copy()
    env["SOURCE_DATE_EPOCH"] = "1700000000"
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    archive = run_tool(dist, release_version, env=env)
    assert int.from_bytes(archive.read_bytes()[4:8], "little") == 0
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        assert members
        for member in members:
            assert member.mtime == 1_700_000_000
            assert member.mode == 0o644
            assert member.uid == 0 and member.gid == 0
            assert member.uname == "" and member.gname == ""
            assert member.isreg()

    unset = os.environ.copy()
    unset.pop("SOURCE_DATE_EPOCH", None)
    default_dist = tmp_path / "default"
    write_stubs(default_dist, release_version)
    default_archive = run_tool(default_dist, release_version, env=unset)
    with tarfile.open(default_archive, "r:gz") as tar:
        members = tar.getmembers()
        assert len(members) == len(directory_files(STATIC))
        assert [member.mtime for member in members] == [0] * len(members)


def test_tag_must_match_the_release_version(tmp_path, release_version):
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    with pytest.raises(ValueError, match="does not match"):
        viewer.build(release_version, "v0.0.0", dist, STATIC)


def test_uv_build_dist_gitignore_is_packaged(tmp_path, release_version):
    """The viewer tool still accepts the marker written by direct uv builds."""
    uv = shutil.which("uv")
    assert uv, "uv is required to build the release distributions"
    dist = tmp_path / "dist"
    env = os.environ.copy()
    # The release job checks out the tag, so the built version is stable.
    # This stand-in gives those same wheel and sdist names without cutting a tag.
    env["SETUPTOOLS_SCM_PRETEND_VERSION"] = release_version
    env.pop("SOURCE_DATE_EPOCH", None)
    completed = subprocess.run(
        [uv, "build", "--out-dir", str(dist)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    gitignore = dist / ".gitignore"
    assert gitignore.is_file() and not gitignore.is_symlink()
    assert (dist / viewer.wheel_name(release_version)).is_file()
    assert (dist / viewer.sdist_name(release_version)).is_file()
    archive = run_tool(dist, release_version, env=env)
    assert archive.is_file()
    assert ".gitignore" not in (dist / "SHA256SUMS").read_text(encoding="utf-8")
    assert gitignore.is_file()


def test_only_a_regular_dist_gitignore_is_skipped(tmp_path, release_version):
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    (dist / ".gitignore").write_text("*\n", encoding="utf-8")
    viewer.build(release_version, f"v{release_version}", dist, STATIC)
    assert ".gitignore" not in (dist / "SHA256SUMS").read_text(encoding="utf-8")

    (dist / ".gitkeep").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match=r"Unexpected file in dist: \.gitkeep"):
        viewer.build(release_version, f"v{release_version}", dist, STATIC)


def test_refuses_a_symlink_or_directory_named_gitignore(tmp_path, release_version):
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    wheel = dist / viewer.wheel_name(release_version)
    (dist / ".gitignore").symlink_to(wheel)
    with pytest.raises(ValueError, match="symlink"):
        viewer.build(release_version, f"v{release_version}", dist, STATIC)

    (dist / ".gitignore").unlink()
    (dist / ".gitignore").mkdir()
    with pytest.raises(ValueError, match="non-file"):
        viewer.build(release_version, f"v{release_version}", dist, STATIC)


def test_refuses_symlink_in_static_directory(tmp_path, release_version):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_bytes(b"<html></html>")
    (static / "app.js").symlink_to(static / "index.html")
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    with pytest.raises(ValueError, match="symlink"):
        viewer.build(release_version, f"v{release_version}", dist, static)


def test_refuses_dotfile_in_static_directory(tmp_path, release_version):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_bytes(b"<html></html>")
    (static / ".gitignore").write_text("*\n", encoding="utf-8")
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    with pytest.raises(ValueError, match="dotfile"):
        viewer.build(release_version, f"v{release_version}", dist, static)


def test_refuses_bytecode_in_static_directory(tmp_path, release_version):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_bytes(b"<html></html>")
    (static / "app.pyc").write_bytes(b"bytecode")
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    with pytest.raises(ValueError, match="bytecode"):
        viewer.build(release_version, f"v{release_version}", dist, static)


def test_refuses_subdirectory_in_static_directory(tmp_path, release_version):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_bytes(b"<html></html>")
    (static / "vendor").mkdir()
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    with pytest.raises(ValueError, match="flat set"):
        viewer.build(release_version, f"v{release_version}", dist, static)


def test_refuses_a_wheel_for_a_different_version(tmp_path, release_version):
    major, minor, patch = (int(part) for part in release_version.split("."))
    other = f"{major}.{minor}.{patch + 1}"
    dist = tmp_path / "dist"
    dist.mkdir()
    wrong = viewer.wheel_name(other)
    (dist / wrong).write_bytes(b"wheel")
    (dist / viewer.sdist_name(release_version)).write_bytes(b"sdist")
    with pytest.raises(ValueError, match=re.escape(f"Unexpected file in dist: {wrong}")):
        viewer.build(release_version, f"v{release_version}", dist, STATIC)


# gzip header: magic, deflate, no flags, mtime 0, XFL 2 (best compression), OS 255 (unknown).
PINNED_GZIP_HEADER = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff"


def test_gzip_header_is_pinned(tmp_path, release_version):
    dist = tmp_path / "dist"
    write_stubs(dist, release_version)
    payload = run_tool(dist, release_version).read_bytes()
    assert payload[:10] == PINNED_GZIP_HEADER
    assert payload[4:8] == b"\x00\x00\x00\x00"
    assert payload[9] == 255


def test_gzip_header_does_not_depend_on_the_running_python(tmp_path, monkeypatch):
    # Python 3.12 builds the gzip header through zlib, which writes OS byte 3 (Unix);
    # 3.13 and later write 255. Emulate the 3.12 default: the pinned header must win.
    real_compress = gzip.compress

    def unix_os_byte(data, compresslevel=9, *, mtime=None):
        out = bytearray(real_compress(data, compresslevel=compresslevel, mtime=mtime))
        out[9] = 3
        return bytes(out)

    monkeypatch.setattr(gzip, "compress", unix_os_byte)
    members = [("index.html", b"<!doctype html>"), ("app.js", b"console.log(1)")]
    first = tmp_path / "a.tar.gz"
    second = tmp_path / "b.tar.gz"
    viewer.write_tarball(first, members, 0)
    viewer.write_tarball(second, members, 0)
    assert first.read_bytes()[:10] == PINNED_GZIP_HEADER
    assert (
        hashlib.sha256(first.read_bytes()).digest() == hashlib.sha256(second.read_bytes()).digest()
    )
    with tarfile.open(first) as archive:
        assert sorted(archive.getnames()) == ["app.js", "index.html"]
