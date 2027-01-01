# SPDX-License-Identifier: Apache-2.0
"""Evaluator views: static report views that installed evaluators ship.

An evaluator package registers its view under the entry point group
``livingproof.evaluator_views``: the entry point's name is the evaluator id
and its value is the package whose ``view/`` folder holds ``index.html`` and
its assets. Only installed, registered packages are read. A name stored in
the results never becomes a path: it can only select one of those packages.

``build_views`` reads each selected view, and ``collect_views`` copies it into
``evaluators/<id>/view/`` of the assembled directory with ``evaluators/views.json``
listing every file's SHA-256. ``serve`` answers the same paths from the same
bytes, without a copy. The viewer loads a view in a sandboxed frame; the
contract is in ``docs/evaluator-views.md``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from importlib import metadata, resources
from importlib.resources.abc import Traversable
from pathlib import Path

GROUP = "livingproof.evaluator_views"
VIEWS_DIR = "evaluators"
VIEWS_FILE = "views.json"
VIEWS_FORMAT = "livingproof-evaluator-views/0"
ENTRY_FILE = "index.html"
EVALUATOR_ID = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{0,98}[a-z0-9])?$")
MAX_VIEW_BYTES = 5 * 1024 * 1024

# Every view's index.html must carry this policy, before any script. The frame
# is sandboxed without same-origin, and this keeps the view from reaching the
# network: it may load its own files and the run files it is given, nothing else.
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; "
    "img-src 'self' blob: data:; media-src 'self' blob:; font-src 'self'; "
    "connect-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'"
)
CSP_META = f'<meta http-equiv="Content-Security-Policy" content="{CSP}">'


class ViewError(Exception):
    """A registered view that cannot be copied."""


@dataclass(frozen=True)
class RegisteredView:
    evaluator: str
    package: str
    version: str
    root: Traversable


def _entry_points() -> Iterable[metadata.EntryPoint]:
    return metadata.entry_points(group=GROUP)


def registered_views() -> dict[str, RegisteredView]:
    """Installed views by evaluator id. Ids that are not plain names are skipped."""
    views: dict[str, RegisteredView] = {}
    for point in sorted(_entry_points(), key=lambda item: item.name):
        if not EVALUATOR_ID.match(point.name) or point.name in views:
            continue
        module = point.load()
        root = resources.files(module.__name__) / "view"
        dist = point.dist
        views[point.name] = RegisteredView(
            evaluator=point.name,
            package=dist.name if dist is not None else module.__name__,
            version=dist.version if dist is not None else "",
            root=root,
        )
    return views


def _walk(node: Traversable, prefix: str = "") -> Iterator[tuple[str, Traversable]]:
    for child in sorted(node.iterdir(), key=lambda item: item.name):
        name = child.name
        if name.startswith(".") or name == "__pycache__" or name.endswith((".py", ".pyc")):
            continue
        if isinstance(child, Path) and child.is_symlink():
            raise ViewError(f"{prefix}{name} is a symlink.")
        if child.is_dir():
            yield from _walk(child, f"{prefix}{name}/")
        elif child.is_file():
            yield f"{prefix}{name}", child


# Documents the browser runs as a page when its address is opened directly. Any
# page in view/ is served at the report's own origin, where the view's frame
# policy does not apply, so every one has to carry the policy element. Types that
# can run script but cannot carry the element are refused: draw SVG inline in the
# view's script, or ship an image format.
PAGE_SUFFIXES = (".html", ".htm")
REFUSED_SUFFIXES = (".svg", ".svgz", ".xhtml", ".xht", ".xml", ".xsl", ".xslt")


def _check_entry(evaluator: str, rel: str, data: bytes) -> None:
    lowered = rel.lower()
    if lowered.endswith(REFUSED_SUFFIXES):
        raise ViewError(
            f"The {evaluator} view ships {rel}, a document type that can run script but "
            "cannot carry the reporter's Content-Security-Policy meta element. Use an image "
            "format, or draw the SVG in the view's script."
        )
    if not lowered.endswith(PAGE_SUFFIXES):
        return
    text = data.decode("utf-8", errors="replace")
    at = text.find(CSP_META)
    script = text.lower().find("<script")
    if at < 0 or (script >= 0 and script < at):
        raise ViewError(
            f"The {evaluator} view's {rel} does not carry the reporter's "
            "Content-Security-Policy meta element before its first script."
        )


def build_views(evaluator_ids: Iterable[str]) -> dict[str, bytes]:
    """The files of the views of the given evaluators that are installed and registered.

    Keys are paths below the report root (``evaluators/<id>/view/<file>`` and
    ``evaluators/views.json``). Empty when no view applies. Assembly writes these
    files; ``serve`` answers requests for them from memory, so both load views the
    same way.
    """
    wanted = set(evaluator_ids)
    installed = registered_views()
    record: dict = {"format": VIEWS_FORMAT, "views": {}}
    out: dict[str, bytes] = {}
    for evaluator in sorted(wanted & installed.keys()):
        view = installed[evaluator]
        if not view.root.is_dir() or not (view.root / ENTRY_FILE).is_file():
            raise ViewError(f"The {evaluator} view has no {ENTRY_FILE}.")
        sums: dict[str, str] = {}
        total = 0
        for rel, source in _walk(view.root):
            data = source.read_bytes()
            total += len(data)
            if total > MAX_VIEW_BYTES:
                raise ViewError(f"The {evaluator} view is larger than {MAX_VIEW_BYTES} bytes.")
            _check_entry(evaluator, rel, data)
            out[f"{VIEWS_DIR}/{evaluator}/view/{rel}"] = data
            sums[rel] = hashlib.sha256(data).hexdigest()
        record["views"][evaluator] = {
            "entry": f"{VIEWS_DIR}/{evaluator}/view/{ENTRY_FILE}",
            "package": view.package,
            "version": view.version,
            "files": sums,
        }
    if record["views"]:
        text = json.dumps(record, indent=2, sort_keys=True) + "\n"
        out[f"{VIEWS_DIR}/{VIEWS_FILE}"] = text.encode("utf-8")
    return out


def collect_views(staging: Path, evaluator_ids: Iterable[str]) -> dict:
    """Copy the views of the given evaluators into the assembled directory.

    Returns the views.json record, empty when no view applies.
    """
    files = build_views(evaluator_ids)
    for rel, data in files.items():
        dest = staging / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    listing = files.get(f"{VIEWS_DIR}/{VIEWS_FILE}")
    return json.loads(listing) if listing else {"format": VIEWS_FORMAT, "views": {}}


NO_VIEWS_META = '<meta name="livingproof-evaluator-views" content="none">'


def mark_views(page: bytes, has_views: bool) -> bytes:
    """Tell the viewer when there is no evaluators/views.json to request."""
    if has_views or NO_VIEWS_META.encode() in page:
        return page
    marker = b'<meta charset="utf-8">'
    if marker in page:
        addition = marker + b"\n" + b"  " + NO_VIEWS_META.encode()
        return page.replace(marker, addition, 1)
    # Leave a custom server page unchanged so the viewer keeps its legacy lookup.
    return page


def is_view_path(parts: list[str]) -> bool:
    """True for the paths that only installed views may answer: views.json and each view folder."""
    return parts[:1] == [VIEWS_DIR] and (parts[1:] == [VIEWS_FILE] or parts[2:3] == ["view"])


def stored_evaluator_ids(results_dir: Path, run_ids: Iterable[str]) -> set[str]:
    """Evaluator ids the given runs store. Used only to choose among installed views."""
    ids: set[str] = set()
    for run_id in run_ids:
        run = json.loads((results_dir / "runs" / run_id / "run.json").read_text(encoding="utf-8"))
        if not isinstance(run, dict):
            continue
        evaluators = run.get("evaluators")
        if not isinstance(evaluators, list):
            continue
        for evaluator in evaluators:
            if isinstance(evaluator, dict) and isinstance(evaluator.get("id"), str):
                ids.add(evaluator["id"])
    return ids
