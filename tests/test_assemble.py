# SPDX-License-Identifier: Apache-2.0
"""`livingproof report assemble` writes one static directory and refuses unsafe input."""

import ast
import importlib.resources
import json
import os
import socket
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import livingproof_results
import pytest
from click.testing import CliRunner
from livingproof_results import (
    BAD_FIXTURES,
    GOLDEN_RUN_ID,
    copy_golden,
    make_bad_fixture,
    open_run,
    run_ids,
    save_run,
    schema_text,
)

from livingproof_reporter import assemble as assemble_module
from livingproof_reporter.assemble import AssembleError, assemble
from livingproof_reporter.cli import report
from livingproof_reporter.server import create_server
from livingproof_reporter.viewer import VIEWER_FILES, read_static_file

ROOT = Path(__file__).resolve().parents[1]
SYMLINK_FIXTURES = ("symlinked-artifact", "unlisted-symlink", "symlink-escape")


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return


def _invoke(results_dir: Path, output: Path):
    return CliRunner().invoke(
        report,
        ["assemble", "--results-dir", str(results_dir), "--output", str(output)],
    )


def _stderr(result) -> str:
    return result.stderr or ""


def _tree_bytes(root: Path) -> tuple:
    """Every relative path plus the bytes of each regular file."""
    rows: list[tuple] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        current = Path(dirpath)
        rows.append(("dir", current.relative_to(root).as_posix()))
        real_dirs: list[str] = []
        for name in dirnames:
            child = current / name
            rel = child.relative_to(root).as_posix()
            if child.is_symlink():
                rows.append(("symlink-dir", rel, os.readlink(child)))
            else:
                real_dirs.append(name)
        dirnames[:] = real_dirs
        for name in sorted(filenames):
            child = current / name
            rel = child.relative_to(root).as_posix()
            if child.is_symlink():
                rows.append(("symlink", rel, os.readlink(child)))
            else:
                rows.append(("file", rel, child.read_bytes()))
    return tuple(rows)


def _runs(index_bytes: bytes) -> list:
    return json.loads(index_bytes.decode("utf-8"))["runs"]


def _index_without_time(root: Path) -> dict:
    """index.json without generated_at, which changes on every write."""
    index = json.loads((root / "index.json").read_text(encoding="utf-8"))
    index.pop("generated_at", None)
    return index


def _files_without_index_time(root: Path) -> dict:
    found: dict = _files(root)
    found["index.json"] = _index_without_time(root)
    return found


def _files(root: Path) -> dict[str, bytes]:
    """Relative path to bytes. Symlinks are refused by the assertion."""
    found: dict[str, bytes] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        current = Path(dirpath)
        kept: list[str] = []
        for name in dirnames:
            child = current / name
            assert not child.is_symlink(), child
            kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            child = current / name
            assert not child.is_symlink(), child
            found[child.relative_to(root).as_posix()] = child.read_bytes()
    return found


def _snapshot(root: Path) -> tuple:
    """Paths, types, bytes and mtimes, so a rewrite of DIR is visible."""
    rows: list[tuple] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        current = Path(dirpath)
        rel_dir = current.relative_to(root).as_posix()
        rows.append(("dir", rel_dir, current.lstat().st_mtime_ns))
        real_dirs: list[str] = []
        for name in dirnames:
            child = current / name
            rel = child.relative_to(root).as_posix()
            info = child.lstat()
            if child.is_symlink():
                rows.append(("symlink-dir", rel, info.st_mtime_ns, os.readlink(child)))
            else:
                real_dirs.append(name)
        dirnames[:] = real_dirs
        for name in sorted(filenames):
            child = current / name
            rel = child.relative_to(root).as_posix()
            info = child.lstat()
            if child.is_symlink():
                rows.append(("symlink", rel, info.st_mtime_ns, os.readlink(child)))
            else:
                rows.append(("file", rel, info.st_mtime_ns, child.read_bytes()))
    return tuple(rows)


def _no_dot_entries(parent: Path) -> None:
    hidden = [entry.name for entry in parent.iterdir() if entry.name.startswith(".")]
    assert hidden == []


def test_assemble_help_lists_flags_and_exit_codes():
    result = CliRunner().invoke(report, ["assemble", "--help"])
    assert result.exit_code == 0
    assert "--results-dir" in result.output
    assert "--output" in result.output
    assert "Exit codes:" in result.output
    assert "0  success" in result.output
    assert "1  refused" in result.output
    assert "2  usage error" in result.output
    assert ".assemble-" in result.output
    assert "safe to delete" in result.output


def test_usage_error_exits_2(tmp_path):
    missing = CliRunner().invoke(report, ["assemble"])
    assert missing.exit_code == 2
    absent = CliRunner().invoke(
        report,
        [
            "assemble",
            "--results-dir",
            str(tmp_path / "missing"),
            "--output",
            str(tmp_path / "out"),
        ],
    )
    assert absent.exit_code == 2
    assert not (tmp_path / "out").exists()


def test_output_file_list_matches_viewer_schema_and_golden_run(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    before = _snapshot(folder)
    out = tmp_path / "out"
    result = _invoke(folder, out)
    assert result.exit_code == 0, _stderr(result)
    assert result.stdout == f"{out.resolve()}\n"
    assert _stderr(result) == ""
    assert _snapshot(folder) == before
    _no_dot_entries(tmp_path)

    files = _files(out)
    run = open_run(folder / "runs" / GOLDEN_RUN_ID)
    expected = set(VIEWER_FILES) | {
        ".nojekyll",
        "run.schema.json",
        "index.json",
        f"runs/{GOLDEN_RUN_ID}/run.json",
    }
    for artifact in run.artifacts:
        expected.add(f"runs/{GOLDEN_RUN_ID}/{artifact.path}")
    assert set(files) == expected
    assert files[".nojekyll"] == b""
    for name in VIEWER_FILES:
        if name == "index.html":
            # The golden run has no evaluator views, so the page tells the viewer not to ask for them.
            expected_page = read_static_file(name).replace(
                b'<meta charset="utf-8">',
                b'<meta charset="utf-8">\n  <meta name="livingproof-evaluator-views" content="none">',
                1,
            )
            assert files[name] == expected_page
        else:
            assert files[name] == read_static_file(name)
    assert files["run.schema.json"] == schema_text().encode("utf-8")
    run_file = f"runs/{GOLDEN_RUN_ID}/run.json"
    assert files[run_file] == (folder / "runs" / GOLDEN_RUN_ID / "run.json").read_bytes()
    for artifact in run.artifacts:
        rel = f"runs/{GOLDEN_RUN_ID}/{artifact.path}"
        source = folder.joinpath("runs", GOLDEN_RUN_ID, *artifact.path.split("/"))
        assert files[rel] == source.read_bytes()
    assert not any(path.endswith(".py") for path in files)
    assert not any("server" in Path(path).parts for path in files)


def test_run_schema_json_matches_schema_text(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    assert (out / "run.schema.json").read_bytes() == schema_text().encode("utf-8")


def test_index_json_is_written_by_rebuild_index(tmp_path, monkeypatch):
    written: list[bytes] = []
    real = livingproof_results.rebuild_index

    def spy(store_dir: Path, **kwargs) -> Path:
        path = real(store_dir, **kwargs)
        written.append(Path(path).read_bytes())
        return path

    monkeypatch.setattr(livingproof_results, "rebuild_index", spy)
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    result = _invoke(folder, out)
    assert result.exit_code == 0, _stderr(result)
    assert written, "rebuild_index did not write index.json"
    assert written[-1] == (out / "index.json").read_bytes()

    side = tmp_path / "side"
    side.mkdir()
    for run_id in run_ids(folder):
        save_run(side, folder / "runs" / run_id)
    assert _index_without_time(out) == _index_without_time(side)


def test_viewer_files_match_the_shipped_static_directory():
    root = importlib.resources.files("livingproof_reporter") / "static"
    shipped = {
        entry.name
        for entry in root.iterdir()
        if entry.is_file()
        and not entry.name.startswith(".")
        and not entry.name.endswith(".py")
        and entry.name != "__pycache__"
    }
    assert shipped == set(VIEWER_FILES)


def test_viewer_bytes_come_from_importlib_resources(tmp_path, monkeypatch):
    folder = copy_golden(tmp_path / "golden")
    payload = {name: f"packaged-{name}\n".encode() for name in sorted(VIEWER_FILES)}

    class _File:
        def __init__(self, data: bytes) -> None:
            self._data = data

        def read_bytes(self) -> bytes:
            return self._data

    class _Static:
        def __truediv__(self, name: str) -> _File:
            return _File(payload[name])

    class _Package:
        def __truediv__(self, name: str) -> _Static:
            assert name == "static"
            return _Static()

    real_files = importlib.resources.files

    def fake_files(package: str):
        if package == "livingproof_reporter":
            return _Package()
        return real_files(package)

    monkeypatch.setattr(importlib.resources, "files", fake_files)
    out = tmp_path / "out"
    result = _invoke(folder, out)
    assert result.exit_code == 0, _stderr(result)
    for name, data in payload.items():
        assert (out / name).read_bytes() == data
    assert (out / "run.schema.json").read_bytes() == schema_text().encode("utf-8")


def test_assemble_is_idempotent(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    before = _snapshot(folder)
    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    assert _invoke(folder, out_a).exit_code == 0
    first = _files_without_index_time(out_a)
    assert _invoke(folder, out_b).exit_code == 0
    assert _files_without_index_time(out_b) == first
    assert _invoke(folder, out_a).exit_code == 0
    assert _files_without_index_time(out_a) == first
    assert _snapshot(folder) == before


def test_replaces_an_empty_output_directory(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    out.mkdir()
    result = _invoke(folder, out)
    assert result.exit_code == 0, _stderr(result)
    assert (out / "index.html").is_file()
    assert (out / "runs" / GOLDEN_RUN_ID / "run.json").is_file()


def test_replaces_a_previous_assemble_that_has_nojekyll(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    marker = out / ".nojekyll"
    marker.write_bytes(b"")
    before = _snapshot(folder)
    result = _invoke(folder, out)
    assert result.exit_code == 0, _stderr(result)
    assert marker.is_file()
    assert not marker.is_symlink()
    assert marker.read_bytes() == b""
    assert (out / "index.html").is_file()
    assert (out / "runs" / GOLDEN_RUN_ID / "run.json").is_file()
    assert _snapshot(folder) == before


def test_replaces_a_previous_assemble_without_nojekyll(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    marker = out / ".nojekyll"
    if marker.is_symlink() or marker.exists():
        marker.unlink()
    before = _snapshot(folder)
    result = _invoke(folder, out)
    assert result.exit_code == 0, _stderr(result)
    assert marker.is_file()
    assert marker.read_bytes() == b""
    assert (out / "index.html").is_file()
    assert _snapshot(folder) == before


def test_replaces_a_previous_assemble_that_has_printable_pages(tmp_path):
    # The CI step in tools/printable/ adds print/ after assembly. A later
    # assemble replaces that report, and the stale pages go with it.
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    page = out / "print" / GOLDEN_RUN_ID / "index.html"
    page.parent.mkdir(parents=True)
    page.write_text("<!doctype html><title>printable</title>\n")
    (out / "print" / "index.json").write_text('{"runs": []}\n')
    result = _invoke(folder, out)
    assert result.exit_code == 0, _stderr(result)
    assert not (out / "print").exists()
    assert (out / "runs" / GOLDEN_RUN_ID / "run.json").is_file()


def test_replaces_output_that_holds_only_nojekyll(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    out.mkdir()
    (out / ".nojekyll").write_bytes(b"")
    result = _invoke(folder, out)
    assert result.exit_code == 0, _stderr(result)
    marker = out / ".nojekyll"
    assert marker.is_file()
    assert not marker.is_symlink()
    assert marker.read_bytes() == b""
    assert (out / "index.html").is_file()
    assert (out / "runs" / GOLDEN_RUN_ID / "run.json").is_file()


def test_refuses_a_nojekyll_directory(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    marker = out / ".nojekyll"
    if marker.is_symlink() or marker.exists():
        marker.unlink()
    marker.mkdir()
    (marker / "keep.txt").write_text("keep\n", encoding="utf-8")
    before = _tree_bytes(out)
    result = _invoke(folder, out)
    stderr = _stderr(result)
    assert result.exit_code == 1
    assert "Refusing to replace the output directory." in stderr
    assert ".nojekyll" in stderr
    assert "Traceback" not in stderr
    assert _tree_bytes(out) == before
    assert (marker / "keep.txt").is_file()


def test_refuses_a_lone_nojekyll_directory(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    out.mkdir()
    marker = out / ".nojekyll"
    marker.mkdir()
    (marker / "keep.txt").write_text("keep\n", encoding="utf-8")
    before = _tree_bytes(out)
    result = _invoke(folder, out)
    stderr = _stderr(result)
    assert result.exit_code == 1
    assert "Refusing to replace the output directory." in stderr
    assert ".nojekyll" in stderr
    assert "Traceback" not in stderr
    assert _tree_bytes(out) == before


def test_refuses_a_nojekyll_symlink(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    marker = out / ".nojekyll"
    if marker.is_symlink() or marker.exists():
        marker.unlink()
    marker.symlink_to("index.html")
    before = _tree_bytes(out)
    result = _invoke(folder, out)
    stderr = _stderr(result)
    assert result.exit_code == 1
    assert "Refusing to replace the output directory." in stderr
    assert ".nojekyll is a symlink." in stderr
    assert "Traceback" not in stderr
    assert _tree_bytes(out) == before
    assert marker.is_symlink()
    assert os.readlink(marker) == "index.html"


def test_refuses_output_that_holds_only_a_git_directory(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    folder_before = _snapshot(folder)
    out = tmp_path / "out"
    out.mkdir()
    git = out / ".git"
    git.mkdir()
    (git / "HEAD").write_bytes(b"ref: refs/heads/main\n")
    (git / "config").write_bytes(b"[core]\n")
    before = _tree_bytes(out)
    result = _invoke(folder, out)
    stderr = _stderr(result)
    assert result.exit_code == 1
    assert stderr.splitlines()[0].startswith("Error:")
    assert "Refusing to replace the output directory." in stderr
    assert ".git" in stderr
    assert "Traceback" not in stderr
    assert _tree_bytes(out) == before
    assert (git / "HEAD").read_bytes() == b"ref: refs/heads/main\n"
    assert _snapshot(folder) == folder_before
    _no_dot_entries(tmp_path)


def test_refuses_output_that_holds_only_an_env_file(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    out.mkdir()
    env = out / ".env"
    env.write_bytes(b"SECRET=1\n")
    before = _tree_bytes(out)
    result = _invoke(folder, out)
    stderr = _stderr(result)
    assert result.exit_code == 1
    assert "Refusing to replace the output directory." in stderr
    assert ".env" in stderr
    assert "Traceback" not in stderr
    assert _tree_bytes(out) == before
    assert env.read_bytes() == b"SECRET=1\n"


def test_creates_missing_output_parents(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "nested" / "site"
    result = _invoke(folder, out)
    assert result.exit_code == 0, _stderr(result)
    assert result.stdout == f"{out.resolve()}\n"
    assert (out / "index.json").is_file()


@pytest.mark.parametrize("name", sorted(BAD_FIXTURES))
@pytest.mark.parametrize("preexisting", [False, True], ids=["absent", "previous"])
def test_nonconforming_folder_exits_1_and_leaves_out_untouched(name, preexisting, tmp_path):
    out = tmp_path / "out"
    good_before = None
    previous = None
    if preexisting:
        good = copy_golden(tmp_path / "good")
        assert _invoke(good, out).exit_code == 0
        previous = _files(out)
        good_before = _snapshot(good)
    else:
        parent_before = {entry.name for entry in tmp_path.iterdir()}

    bad = make_bad_fixture(name, tmp_path / "bad")
    bad_before = _snapshot(bad)
    result = _invoke(bad, out)
    assert result.exit_code == 1
    assert "Results folder does not conform." in _stderr(result)
    assert BAD_FIXTURES[name] in _stderr(result)
    assert _snapshot(bad) == bad_before
    _no_dot_entries(tmp_path)
    if preexisting:
        assert _files(out) == previous
        assert good_before is not None
        assert _snapshot(good) == good_before
    else:
        assert not out.exists()
        assert {entry.name for entry in tmp_path.iterdir()} == parent_before | {"bad"}


def test_symlink_fixtures_are_part_of_the_bad_fixture_set():
    assert set(SYMLINK_FIXTURES) <= set(BAD_FIXTURES)


def test_failure_during_copy_leaves_no_partial_output(tmp_path, monkeypatch):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"

    def boom(*args, **kwargs):
        raise OSError("simulated failure during copy")

    monkeypatch.setattr(
        "livingproof_reporter.assemble.livingproof_results.save_run",
        boom,
    )
    with pytest.raises(OSError, match="simulated failure"):
        assemble(folder, out)
    assert not out.exists()
    _no_dot_entries(tmp_path)


def test_failure_during_copy_leaves_a_previous_assemble_untouched(tmp_path, monkeypatch):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    before = _snapshot(out)

    def boom(*args, **kwargs):
        raise OSError("simulated failure during copy")

    monkeypatch.setattr(
        "livingproof_reporter.assemble.livingproof_results.save_run",
        boom,
    )
    with pytest.raises(OSError, match="simulated failure"):
        assemble(folder, out)
    assert _snapshot(out) == before
    _no_dot_entries(tmp_path)


def test_failed_assemble_removes_parents_it_created(tmp_path, monkeypatch):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "nested" / "site"

    def boom(*args, **kwargs):
        raise OSError("simulated failure during copy")

    monkeypatch.setattr(
        "livingproof_reporter.assemble.livingproof_results.save_run",
        boom,
    )
    with pytest.raises(OSError, match="simulated failure"):
        assemble(folder, out)
    assert not out.exists()
    assert not (tmp_path / "nested").exists()


def test_refuses_symlink_results_dir(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    before = _snapshot(folder)
    link = tmp_path / "linked-results"
    link.symlink_to(folder, target_is_directory=True)
    out = tmp_path / "out"
    result = _invoke(link, out)
    assert result.exit_code == 1
    assert "symlink" in _stderr(result)
    assert not out.exists()
    assert _snapshot(folder) == before
    _no_dot_entries(tmp_path)


def test_refuses_symlink_output(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "out"
    link.symlink_to(target, target_is_directory=True)
    result = _invoke(folder, link)
    assert result.exit_code == 1
    assert "symlink" in _stderr(result)
    assert list(target.iterdir()) == []
    assert link.is_symlink()


def test_refuses_symlink_ancestor_of_output(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    real = tmp_path / "real-parent"
    real.mkdir()
    link = tmp_path / "linked-parent"
    link.symlink_to(real, target_is_directory=True)
    out = link / "site"
    result = _invoke(folder, out)
    assert result.exit_code == 1
    assert "symlink" in _stderr(result)
    assert list(real.iterdir()) == []


def test_refuses_symlink_ancestor_of_results_dir(tmp_path):
    real = tmp_path / "real-parent"
    real.mkdir()
    folder = copy_golden(real / "golden")
    before = _snapshot(folder)
    link = tmp_path / "linked-parent"
    link.symlink_to(real, target_is_directory=True)
    out = tmp_path / "out"
    result = _invoke(link / "golden", out)
    assert result.exit_code == 1
    assert "symlink" in _stderr(result)
    assert not out.exists()
    assert _snapshot(folder) == before


def test_refuses_output_inside_results_dir(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    before = _snapshot(folder)
    out = folder / "site"
    result = _invoke(folder, out)
    assert result.exit_code == 1
    assert "--output is inside --results-dir." in _stderr(result)
    assert not out.exists()
    assert _snapshot(folder) == before


def test_refuses_results_dir_inside_output(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    folder = copy_golden(out / "runs")
    before = _snapshot(out)
    result = _invoke(folder, out)
    assert result.exit_code == 1
    assert "--results-dir is inside --output." in _stderr(result)
    assert _snapshot(out) == before


def test_refuses_the_same_directory_for_input_and_output(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    before = _snapshot(folder)
    result = _invoke(folder, folder)
    assert result.exit_code == 1
    assert "--output is the same directory as --results-dir." in _stderr(result)
    assert _snapshot(folder) == before


def test_refuses_to_replace_a_conforming_results_folder(tmp_path):
    source = copy_golden(tmp_path / "source")
    out = copy_golden(tmp_path / "out")
    before = _tree_bytes(out)
    result = _invoke(source, out)
    assert result.exit_code == 1
    assert "Refusing to replace the output directory." in _stderr(result)
    assert "Traceback" not in _stderr(result)
    assert _tree_bytes(out) == before


def test_refuses_swapped_results_dir_and_output(tmp_path):
    live = copy_golden(tmp_path / "live")
    previous = tmp_path / "previous"
    assert _invoke(live, previous).exit_code == 0
    before = _tree_bytes(live)
    result = _invoke(previous, live)
    assert result.exit_code == 1
    assert "Refusing to replace the output directory." in _stderr(result)
    assert "Traceback" not in _stderr(result)
    assert _tree_bytes(live) == before


def test_refuses_previous_assemble_with_notes_beside_runs(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    (out / "runs" / "NOTES.txt").write_text("notes\n", encoding="utf-8")
    before = _tree_bytes(out)
    result = _invoke(folder, out)
    assert result.exit_code == 1
    assert "Refusing to replace the output directory." in _stderr(result)
    assert "Traceback" not in _stderr(result)
    assert _tree_bytes(out) == before


def test_refuses_previous_assemble_with_unlisted_file_in_a_run(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    (out / "runs" / GOLDEN_RUN_ID / "NOTES.txt").write_text("extra\n", encoding="utf-8")
    before = _tree_bytes(out)
    result = _invoke(folder, out)
    assert result.exit_code == 1
    assert "Refusing to replace the output directory." in _stderr(result)
    assert "Traceback" not in _stderr(result)
    assert _tree_bytes(out) == before


def test_refuses_directory_that_contains_only_index_html(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    out.mkdir()
    (out / "index.html").write_bytes(b"<html></html>\n")
    before = _tree_bytes(out)
    result = _invoke(folder, out)
    assert result.exit_code == 1
    assert "Refusing to replace the output directory." in _stderr(result)
    assert "Traceback" not in _stderr(result)
    assert _tree_bytes(out) == before


def test_output_dotdot_through_missing_directory_exits_1(tmp_path, monkeypatch):
    folder = copy_golden(tmp_path / "golden")
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(
        report,
        ["assemble", "--results-dir", str(folder), "--output", "nonexist/../out"],
    )
    stderr = _stderr(result)
    assert result.exit_code == 1
    assert stderr.splitlines()[0].startswith("Error:")
    assert "Traceback" not in stderr
    assert not (tmp_path / "nonexist").exists()
    assert not (tmp_path / "out").exists()


def _assemble_strays(parent: Path) -> list[str]:
    return sorted(
        entry.name
        for entry in parent.iterdir()
        if ".assemble-" in entry.name or ".replaced-" in entry.name
    )


def test_output_ending_in_dotdot_is_refused_before_staging(tmp_path, monkeypatch):
    folder = copy_golden(tmp_path / "golden")
    assembled = tmp_path / "A"
    assert _invoke(folder, assembled).exit_code == 0
    before = _snapshot(assembled)
    folder_before = _snapshot(folder)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(
        report,
        ["assemble", "--results-dir", str(folder), "--output", "A/runs/.."],
    )
    stderr = _stderr(result)
    lines = stderr.splitlines()
    assert result.exit_code == 1
    assert lines[0] == "Error: Refusing an output path."
    assert any(line == "--output A/runs/.. ends in '..'." for line in lines[1:])
    assert "Device or resource busy" not in stderr
    assert "Traceback" not in stderr
    assert _snapshot(assembled) == before
    assert _snapshot(folder) == folder_before
    assert _assemble_strays(tmp_path) == []
    assert _assemble_strays(assembled) == []
    assert _assemble_strays(assembled / "runs") == []


def test_oserror_during_assemble_exits_1_with_a_reason(tmp_path, monkeypatch):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"

    def boom(*args, **kwargs):
        raise OSError("simulated failure during copy")

    monkeypatch.setattr(
        "livingproof_reporter.assemble.livingproof_results.save_run",
        boom,
    )
    result = _invoke(folder, out)
    stderr = _stderr(result)
    assert result.exit_code == 1
    assert stderr.splitlines()[0].startswith("Error: Could not write the assembled directory.")
    assert "simulated failure during copy" in stderr
    assert "Traceback" not in stderr
    assert not out.exists()
    _no_dot_entries(tmp_path)


def test_refuses_to_replace_a_foreign_directory(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    out.mkdir()
    (out / "notes.txt").write_text("keep\n", encoding="utf-8")
    (out / "other").mkdir()
    before = _snapshot(out)
    result = _invoke(folder, out)
    assert result.exit_code == 1
    assert "Refusing to replace the output directory." in _stderr(result)
    assert "notes.txt" in _stderr(result)
    assert "other" in _stderr(result)
    assert _snapshot(out) == before
    _no_dot_entries(tmp_path)


def test_assemble_module_imports_no_server_or_network():
    source = Path(assemble_module.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    forbidden = ("http", "socket", "urllib", "results_github_actions", "server")
    offenders = [
        name
        for name in modules
        if name.split(".", 1)[0] in forbidden or "results_github_actions" in name
    ]
    assert offenders == []


def test_importing_assemble_does_not_import_the_server():
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import livingproof_reporter.assemble; "
                "assert 'livingproof_reporter.server' not in sys.modules"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert probe.returncode == 0, probe.stderr


def test_assemble_does_not_open_a_socket(tmp_path, monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("socket.socket was called")

    monkeypatch.setattr(socket, "socket", boom)
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    result = _invoke(folder, out)
    assert result.exit_code == 0, _stderr(result)
    assert (out / "index.json").is_file()


def test_serve_reads_the_assembled_directory(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    server = create_server(out, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        served_index = urlopen(f"{base}/index.json").read()
        assert served_index == (out / "index.json").read_bytes()
        assert _runs(served_index) == _runs((folder / "index.json").read_bytes())
        index = json.loads(served_index.decode("utf-8"))
        manifest = index["runs"][0]["manifest"]
        served_run = urlopen(f"{base}/{manifest}").read()
        assert served_run == (folder / manifest).read_bytes()
        run_doc = json.loads(served_run.decode("utf-8"))
        artifact = run_doc["artifacts"][0]
        rel = "/".join(quote(part, safe="") for part in artifact["path"].split("/"))
        served = urlopen(f"{base}/runs/{quote(GOLDEN_RUN_ID, safe='')}/{rel}").read()
        source = folder.joinpath("runs", GOLDEN_RUN_ID, *artifact["path"].split("/"))
        assert served == source.read_bytes()
        assert (
            served
            == (out / "runs" / GOLDEN_RUN_ID).joinpath(*artifact["path"].split("/")).read_bytes()
        )
    finally:
        server.shutdown()
        server.server_close()


def test_static_host_serves_an_assembled_report_under_a_repository_prefix(tmp_path):
    """The assembled directory loads under /<repo>/, as a GitHub Pages project site does."""
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "livingproof-reporter"
    assert _invoke(folder, out).exit_code == 0
    handler = partial(_QuietHandler, directory=str(tmp_path))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{httpd.server_address[1]}/livingproof-reporter/"
        page = urlopen(base).read()
        assert page == (out / "index.html").read_bytes()
        assert b'href="style.css"' in page
        assert b'src="app.js"' in page
        assert b'src="run-files.js"' in page
        assert b'href="/' not in page
        assert b'src="/' not in page
        for name in ("style.css", "app.js", "run-files.js", "run.schema.json"):
            assert urlopen(base + name).read() == (out / name).read_bytes()
        served_index = urlopen(base + "index.json").read()
        assert served_index == (out / "index.json").read_bytes()
        assert _runs(served_index) == _runs((folder / "index.json").read_bytes())
        manifest = json.loads(served_index.decode("utf-8"))["runs"][0]["manifest"]
        served_run = urlopen(base + manifest).read()
        assert served_run == (folder / manifest).read_bytes()
        run_doc = json.loads(served_run.decode("utf-8"))
        artifact = run_doc["artifacts"][0]
        rel = "/".join(quote(part, safe="") for part in artifact["path"].split("/"))
        served = urlopen(f"{base}runs/{quote(GOLDEN_RUN_ID, safe='')}/{rel}").read()
        source = folder.joinpath("runs", GOLDEN_RUN_ID, *artifact["path"].split("/"))
        assert served == source.read_bytes()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_static_host_serves_assembled_files_without_the_reporter_server(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    handler = partial(_QuietHandler, directory=str(out))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        assert urlopen(f"{base}/").read() == (out / "index.html").read_bytes()
        assert urlopen(f"{base}/app.js").read() == (out / "app.js").read_bytes()
        assert urlopen(f"{base}/run.schema.json").read() == schema_text().encode("utf-8")
        assert urlopen(f"{base}/index.json").read() == (out / "index.json").read_bytes()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_viewer_probe_loads_the_golden_run_from_the_shipped_schema(tmp_path, node):
    folder = copy_golden(tmp_path / "golden")
    out = tmp_path / "out"
    assert _invoke(folder, out).exit_code == 0
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    runs = {
        entry["manifest"]: json.loads((out / entry["manifest"]).read_text(encoding="utf-8"))
        for entry in index["runs"]
    }
    schema = json.loads((out / "run.schema.json").read_text(encoding="utf-8"))
    done = subprocess.run(
        [node, str(ROOT / "tests" / "viewer_probe.js")],
        input=json.dumps({"index": index, "runs": runs, "schema": schema}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    records = json.loads(done.stdout)
    (record,) = [item for item in records if item["id"] == GOLDEN_RUN_ID]
    assert record["formatProblem"] is None
    assert record["results"]


@pytest.mark.parametrize("role", ["trial", "image", "log"])
def test_a_run_with_an_unnamed_role_is_refused(role, tmp_path):
    # results 3 closes the run.json role list. One run with a role that is neither
    # named nor x- prefixed makes assemble refuse the whole folder, before any output.
    folder = copy_golden(tmp_path / "results")
    (manifest,) = folder.glob(f"runs/{GOLDEN_RUN_ID}/run.json")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["artifacts"][0]["role"] = role
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    out = tmp_path / "out"
    with pytest.raises(AssembleError) as caught:
        assemble(folder, out)
    assert any("artifacts/0/role" in problem for problem in caught.value.problems)
    assert not out.exists()


def test_output_with_dotdot_after_a_folder_is_refused_and_keeps_the_previous_assemble(
    tmp_path, monkeypatch
):
    folder = copy_golden(tmp_path / "golden")
    assembled = tmp_path / "A"
    assert _invoke(folder, assembled).exit_code == 0
    before = _snapshot(assembled)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(
        report,
        ["assemble", "--results-dir", str(folder), "--output", "A/../A"],
    )
    stderr = _stderr(result)
    lines = stderr.splitlines()
    assert result.exit_code == 1
    assert lines[0] == "Error: Refusing an output path."
    assert any("--output A/../A" in line and "'..'" in line for line in lines[1:])
    assert "Traceback" not in stderr
    assert _snapshot(assembled) == before
    assert _assemble_strays(tmp_path) == []
    assert _assemble_strays(assembled) == []


def test_output_with_leading_dotdot_is_still_accepted(tmp_path, monkeypatch):
    folder = copy_golden(tmp_path / "golden")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    result = CliRunner().invoke(
        report,
        ["assemble", "--results-dir", str(folder), "--output", "../site"],
    )
    assert result.exit_code == 0, _stderr(result)
    assert (tmp_path / "site" / "index.html").is_file()


def test_output_holding_the_current_directory_is_refused_clearly(tmp_path, monkeypatch):
    folder = copy_golden(tmp_path / "golden")
    assembled = tmp_path / "A"
    assert _invoke(folder, assembled).exit_code == 0
    before = _snapshot(assembled)
    for cwd, output in ((assembled, "."), (assembled / "runs", str(assembled))):
        monkeypatch.chdir(cwd)
        result = CliRunner().invoke(
            report,
            ["assemble", "--results-dir", str(folder), "--output", output],
        )
        stderr = _stderr(result)
        lines = stderr.splitlines()
        assert result.exit_code == 1, output
        assert lines[0] == "Error: Refusing an output path."
        assert any("Run assemble from outside the output folder." in line for line in lines[1:])
        assert "Device or resource busy" not in stderr
        assert "Traceback" not in stderr
        assert _snapshot(assembled) == before
        assert _assemble_strays(tmp_path) == []
        assert _assemble_strays(assembled) == []
