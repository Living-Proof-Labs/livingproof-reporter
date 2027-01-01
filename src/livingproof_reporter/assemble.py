# SPDX-License-Identifier: Apache-2.0
"""Assemble the static viewer and a results folder into one directory.

The only input is a local results folder. Remote stores are pulled into one
by their own adapter before this runs. This module does not import a store
adapter, and it does not serve files or open a network connection.

Evaluator views come only from installed evaluator packages that register
one (see ``views.py``). For each evaluator that the runs listed in
``index.json`` store and that also has a registered view, the view is copied
into ``evaluators/<id>/view/`` with its checksums in ``evaluators/views.json``.
Nothing in the results is copied as a view, and a stored name is never used as a path.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
from pathlib import Path

import livingproof_results

from .viewer import SCHEMA_FILE, VIEWER_FILES, read_static_file
from .views import VIEWS_DIR, ViewError, collect_views, mark_views, stored_evaluator_ids

RUNS_DIR = "runs"
# Printable pages a CI step writes after assembly (tools/printable/).
# Assemble never writes it; a new assemble drops it like the rest.
PRINT_DIR = "print"
INDEX_FILE = "index.json"
NOJEKYLL_FILE = ".nojekyll"
ROOT_FILES = VIEWER_FILES | {SCHEMA_FILE, INDEX_FILE}


class AssembleError(Exception):
    """Raised when assemble refuses to write. The command turns this into exit 1."""

    def __init__(self, reason: str, problems: list[str]) -> None:
        self.reason = reason
        self.problems = list(problems)
        lines = [reason, *self.problems]
        super().__init__("\n".join(lines))


def additional_root_files() -> list[tuple[str, bytes]]:
    """Extra files placed beside the viewer.

    Nothing is added today. Custom evaluator views are not copied. Whether
    and how they would be delivered is left open.
    """
    return []


def assemble(results_dir: Path, output: Path) -> Path:
    """Write the viewer, an empty ``.nojekyll``, and ``results_dir`` into ``output``.

    Returns the real path of ``output``. ``output`` is left byte-for-byte
    unchanged when this raises. A successful repeat replaces ``output`` only
    when it is missing, empty, holds only a regular ``.nojekyll`` file, or is
    a conforming previous assemble. A regular ``.nojekyll`` beside that
    assemble is optional, so an older assemble that has none is still replaced.
    """
    results_dir = Path(results_dir)
    output = Path(output)
    _refuse_output_ending_in_dotdot(output)
    _refuse_dotdot_after_a_folder(output)
    _refuse_output_holding_cwd(output)
    _refuse_symlinks(results_dir, output)
    _refuse_output_climbs_through_missing(output)
    _refuse_overlap(results_dir, output)
    _refuse_unreplaceable(output)
    try:
        livingproof_results.check_conformance(results_dir)
    except livingproof_results.ConformanceError as exc:
        raise AssembleError("Results folder does not conform.", list(exc.problems)) from exc

    created_parents = _create_missing_parents(output)
    staging: Path | None = None
    try:
        staging = Path(tempfile.mkdtemp(dir=output.parent, prefix=f".{output.name}.assemble-"))
        _populate(staging, results_dir)
        try:
            livingproof_results.check_conformance(staging)
        except livingproof_results.ConformanceError as exc:
            raise AssembleError(
                "Assembled directory does not conform.", list(exc.problems)
            ) from exc
        _swap_into_place(staging, output)
        staging = None
    except BaseException:
        if staging is not None and _lexists(staging):
            shutil.rmtree(staging)
        if not _lexists(output):
            _remove_created_parents(created_parents)
        raise
    return output.resolve()


def _populate(staging: Path, results_dir: Path) -> None:
    for name in sorted(VIEWER_FILES):
        if not _is_viewer_filename(name):
            raise AssembleError(
                "Refusing a viewer file name.",
                [f"{name!r} is not a static viewer file that can be copied."],
            )
        (staging / name).write_bytes(read_static_file(name))
    (staging / SCHEMA_FILE).write_bytes(livingproof_results.schema_text().encode("utf-8"))
    for name, data in sorted(additional_root_files(), key=lambda item: item[0]):
        if not _is_viewer_filename(name) or name in ROOT_FILES or name == RUNS_DIR:
            raise AssembleError(
                "Refusing an evaluator view file name.",
                [f"{name!r} cannot be placed at the root of the assembled directory."],
            )
        (staging / name).write_bytes(data)
    # Written here, not through ``additional_root_files`` or
    # ``_is_viewer_filename``: both reject dotfiles on purpose.
    (staging / NOJEKYLL_FILE).write_bytes(b"")
    listed_ids = _copy_runs(staging, results_dir)
    try:
        views = collect_views(staging, stored_evaluator_ids(staging, listed_ids))
    except ViewError as exc:
        raise AssembleError("Refusing an evaluator view.", [str(exc)]) from exc
    page = staging / "index.html"
    page.write_bytes(mark_views(page.read_bytes(), bool(views["views"])))


def _is_viewer_filename(name: str) -> bool:
    return (
        name not in ("", ".", "..")
        and not name.startswith(".")
        and not name.endswith(".py")
        and name != "__pycache__"
        and "/" not in name
        and "\\" not in name
    )


def _copy_runs(staging: Path, results_dir: Path) -> list[str]:
    """Copy only runs listed in incoming ``index.json``, then rebuild ``index.json``.

    Unlisted older runs kept beyond ``limit`` are not copied into the assembled output.
    The index is rebuilt with the incoming ``limit``, ``source``, and ``more_available``
    so a capped history stays capped without publishing an unlisted run.
    """
    listed_ids, limit, source, more_available = _incoming_descriptor(results_dir)
    if not listed_ids:
        (staging / RUNS_DIR).mkdir()
    for run_id in listed_ids:
        livingproof_results.save_run(staging, results_dir / RUNS_DIR / run_id)
    livingproof_results.rebuild_index(
        staging, limit=limit, source=source, more_available=more_available
    )
    return listed_ids


def _incoming_descriptor(
    results_dir: Path,
) -> tuple[list[str], int | None, dict[str, str] | None, bool | None]:
    """Return listed run ids, ``limit``, ``source``, and ``more_available`` from ``index.json``.

    An index written before the descriptor existed has none of the descriptor keys, so
    ``limit``, ``source``, and ``more_available`` are ``None``. If a partial descriptor
    sets ``limit`` without ``more_available`` and ``runs/`` contains extra unlisted runs,
    ``more_available`` is returned as ``True`` so dropping those unlisted runs preserves
    the cap notice.
    """
    index = json.loads((results_dir / INDEX_FILE).read_text(encoding="utf-8"))
    listed_ids = [entry["id"] for entry in index["runs"]]
    limit = index.get("limit")
    # JSON Schema's integer type also admits 3.0.
    parsed_limit = None if limit is None else int(limit)
    more_available = index.get("more_available")
    if (
        more_available is None
        and parsed_limit is not None
        and len(livingproof_results.run_ids(results_dir)) > len(listed_ids)
    ):
        more_available = True
    return listed_ids, parsed_limit, index.get("source"), more_available


def _refuse_symlinks(results_dir: Path, output: Path) -> None:
    for label, path in (("--results-dir", results_dir), ("--output", output)):
        link = _symlink_component(path)
        if link is None:
            continue
        if link == path.absolute():
            detail = f"{label} is a symlink."
        else:
            detail = f"{label} has a symlink ancestor: {link}"
        raise AssembleError("Refusing a symlink.", [detail])


def _refuse_overlap(results_dir: Path, output: Path) -> None:
    dir_real = results_dir.absolute().resolve()
    out_real = output.absolute().resolve()
    if dir_real == out_real:
        problem = "--output is the same directory as --results-dir."
    elif out_real.is_relative_to(dir_real):
        problem = "--output is inside --results-dir."
    elif dir_real.is_relative_to(out_real):
        problem = "--results-dir is inside --output."
    else:
        return
    raise AssembleError("Refusing overlapping directories.", [problem])


def _refuse_output_climbs_through_missing(output: Path) -> None:
    """Refuse ``..`` that climbs through a directory which does not exist.

    Checked with ``lstat`` before any directory is created, so a path such as
    ``nonexist/../out`` cannot leave ``nonexist/`` behind.
    """
    cursor = output.absolute().parent
    while not _lexists(cursor):
        if ".." in cursor.parts:
            raise AssembleError(
                "Refusing an output path.",
                ["--output climbs through a directory that does not exist."],
            )
        if cursor.parent == cursor:
            break
        cursor = cursor.parent


def _refuse_output_ending_in_dotdot(output: Path) -> None:
    """Refuse a raw ``--output`` whose final path part is ``..``.

    The final part is read before the path is normalised and before any
    directory, staging directory, or backup is created. ``A/runs/..`` would
    otherwise build the replacement inside ``A``.
    """
    if output.name != "..":
        return
    raise AssembleError(
        "Refusing an output path.",
        [f"--output {output} ends in '..'."],
    )


def _refuse_dotdot_after_a_folder(output: Path) -> None:
    """Refuse a raw ``--output`` with a ``..`` part after a folder name.

    ``A/../A`` names ``A`` only once the path is normalised, and the swap
    would move the previous assemble aside under one spelling and fail to put
    the new one in place under the other. Leading ``..`` parts, as in
    ``../site``, are kept: they name one folder without doubling back.
    Checked before anything is created, moved or replaced.
    """
    parts = list(output.parts)
    while parts and parts[0] == "..":
        parts.pop(0)
    if ".." not in parts:
        return
    raise AssembleError(
        "Refusing an output path.",
        [f"--output {output} has '..' after a folder name. Pass the path without it."],
    )


def _refuse_output_holding_cwd(output: Path) -> None:
    """Refuse an ``--output`` that is the current directory or holds it.

    The previous assemble is replaced by renaming it aside, and a directory
    a process is working in cannot be renamed on every system ("Device or
    resource busy"). Checked before anything is created, moved or replaced.
    """
    if not _lexists(output):
        return
    cwd = Path.cwd().resolve()
    target = output.absolute().resolve()
    if cwd != target and target not in cwd.parents:
        return
    raise AssembleError(
        "Refusing an output path.",
        [
            f"--output {output} is the current directory or holds it.",
            "Run assemble from outside the output folder.",
        ],
    )


def _refuse_unreplaceable(output: Path) -> None:
    """Replace only an empty directory or a conforming previous assemble.

    A directory that holds only a regular ``.nojekyll`` file counts as empty.
    A previous assemble has every viewer file, ``run.schema.json``,
    ``index.json`` and ``runs/``, and ``check_conformance`` accepts it. A
    regular ``.nojekyll`` beside those names is optional, including when an
    older assemble has none, and so are the ``evaluators/`` folder of views
    and the ``print/`` folder of printable pages a CI step adds. A ``.nojekyll`` directory or symlink, a results
    folder, a partial copy, or extra files under ``runs/`` are refused.
    """
    if not _lexists(output):
        return
    if _is_symlink(output):
        raise AssembleError("Refusing a symlink.", ["--output is a symlink."])
    if not stat.S_ISDIR(output.lstat().st_mode):
        raise AssembleError(
            "Refusing to replace the output directory.",
            ["--output is not a directory."],
        )
    entries = sorted(output.iterdir(), key=lambda item: item.name)
    if not entries or _only_regular_nojekyll(entries):
        return
    problems = _root_set_problems(entries)
    if problems:
        raise AssembleError("Refusing to replace the output directory.", problems)
    try:
        livingproof_results.check_conformance(output)
    except livingproof_results.ConformanceError as exc:
        raise AssembleError(
            "Refusing to replace the output directory.",
            list(exc.problems),
        ) from exc


def _only_regular_nojekyll(entries: list[Path]) -> bool:
    """True when ``entries`` is exactly one regular ``.nojekyll`` file."""
    if len(entries) != 1:
        return False
    entry = entries[0]
    if entry.name != NOJEKYLL_FILE or _is_symlink(entry):
        return False
    return stat.S_ISREG(entry.lstat().st_mode)


def _root_set_problems(entries: list[Path]) -> list[str]:
    """Problems when ``entries`` are not one previous assemble.

    A regular ``.nojekyll`` file is optional. A directory or symlink of that
    name is refused, and the file is not required, so an older assemble that
    has none still matches.
    """
    required = ROOT_FILES | {RUNS_DIR}
    problems: list[str] = []
    names: set[str] = set()
    for entry in entries:
        name = entry.name
        names.add(name)
        if _is_symlink(entry):
            problems.append(f"{name} is a symlink.")
            continue
        mode = entry.lstat().st_mode
        if name in ROOT_FILES and stat.S_ISREG(mode):
            continue
        if name in (RUNS_DIR, VIEWS_DIR, PRINT_DIR) and stat.S_ISDIR(mode):
            continue
        if name == NOJEKYLL_FILE and stat.S_ISREG(mode):
            continue
        kind = "directory" if stat.S_ISDIR(mode) else "file"
        problems.append(f"unexpected {kind} {name!r}.")
    for name in sorted(required - names):
        problems.append(f"missing {name}.")
    return problems


def _swap_into_place(staging: Path, output: Path) -> None:
    """Move ``staging`` to ``output``. On failure, ``output`` keeps its old bytes."""
    if not _lexists(output):
        os.rename(staging, output)
        return
    backup = Path(tempfile.mkdtemp(dir=output.parent, prefix=f".{output.name}.replaced-"))
    backup.rmdir()
    os.rename(output, backup)
    try:
        os.rename(staging, output)
    except BaseException:
        os.rename(backup, output)
        raise
    # backup is the previous empty or assemble-shaped tree, already replaced.
    shutil.rmtree(backup)


def _create_missing_parents(output: Path) -> list[Path]:
    missing: list[Path] = []
    cursor = output.parent
    while not _lexists(cursor):
        missing.append(cursor)
        if cursor.parent == cursor:
            break
        cursor = cursor.parent
    created: list[Path] = []
    for directory in reversed(missing):
        directory.mkdir()
        created.append(directory)
    return created


def _remove_created_parents(created: list[Path]) -> None:
    for directory in reversed(created):
        try:
            directory.rmdir()
        except OSError:
            break


def _symlink_component(path: Path) -> Path | None:
    """Return a symlink on ``path`` without following links, or None."""
    absolute = path.absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        if _is_symlink(current):
            return current
        current = current / part
        if not _lexists(current):
            return None
    if _is_symlink(current):
        return current
    return None


def _lexists(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _is_symlink(path: Path) -> bool:
    try:
        return stat.S_ISLNK(path.lstat().st_mode)
    except FileNotFoundError:
        return False
