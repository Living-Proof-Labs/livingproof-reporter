# SPDX-License-Identifier: Apache-2.0
"""Build the deterministic static-viewer release tarball and SHA256SUMS.

The archive is a flat set of regular files from ``src/livingproof_reporter/static``.
It is a GitHub release asset for consumers outside this Python package. PyPI
publication still uploads only the wheel and sdist.

Members are sorted. Each member is mode 0644, uid 0, gid 0, with empty user and
group names. Member mtime is ``SOURCE_DATE_EPOCH`` when that variable is set,
otherwise 0. The gzip header is written here rather than by ``gzip.compress``:
mtime 0, XFL 2 and OS byte 255 ("unknown"). Python's own defaults for the XFL
and OS bytes differ between versions (3.12 writes OS 3, 3.13 and later 255), so
pinning them lets a package job on any supported Python produce the same bytes
from the same sources.
"""

import argparse
import hashlib
import io
import os
import re
import struct
import tarfile
import zlib
from collections.abc import Mapping
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_STATIC = REPO / "src" / "livingproof_reporter" / "static"
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
WHEEL_NAME = re.compile(
    r"livingproof_reporter-"
    r"(?P<version>(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))"
    r"-py3-none-any\.whl"
)
# ustar stores mtime in 11 octal digits. The high bit is reserved.
USTAR_MTIME_LIMIT = 8**11
# uv build writes this into --out-dir. It is not a release asset. Every other
# name in that directory, including other dotfiles, is refused.
DIST_GITIGNORE = ".gitignore"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def require_version(version: str) -> str:
    require(
        bool(VERSION.fullmatch(version)),
        f"Expected a stable release version X.Y.Z, got {version!r}",
    )
    return version


def wheel_name(version: str) -> str:
    return f"livingproof_reporter-{require_version(version)}-py3-none-any.whl"


def sdist_name(version: str) -> str:
    return f"livingproof_reporter-{require_version(version)}.tar.gz"


def archive_name(version: str) -> str:
    return f"livingproof-reporter-viewer-{require_version(version)}.tar.gz"


def version_from_wheel_name(name: str) -> str:
    match = WHEEL_NAME.fullmatch(name)
    require(match is not None, f"Unexpected wheel filename: {name}")
    return require_version(match.group("version"))


def checksum_names(version: str) -> list[str]:
    """Wheel first, then the tar.gz names in ``sha256sum *.whl *.tar.gz`` order."""
    version = require_version(version)
    return [wheel_name(version), *sorted([archive_name(version), sdist_name(version)])]


def archive_mtime(environ: Mapping[str, str] | None = None) -> int:
    env = os.environ if environ is None else environ
    raw = env.get("SOURCE_DATE_EPOCH")
    if raw is None or raw == "":
        return 0
    require(
        raw.isascii() and raw.isdigit(),
        f"SOURCE_DATE_EPOCH must be a non-negative integer, got {raw!r}",
    )
    mtime = int(raw)
    require(mtime < USTAR_MTIME_LIMIT, f"SOURCE_DATE_EPOCH {mtime} does not fit in a ustar header")
    return mtime


def collect_static(static_dir: Path) -> list[tuple[str, bytes]]:
    require(
        static_dir.is_dir() and not static_dir.is_symlink(),
        f"Missing static directory: {static_dir}",
    )
    members: list[tuple[str, bytes]] = []
    for path in sorted(static_dir.iterdir(), key=lambda item: item.name):
        name = path.name
        require(not name.startswith("."), f"Refusing dotfile in the viewer tarball: {name}")
        require(
            name != "__pycache__" and not name.endswith(".pyc"),
            f"Refusing bytecode in the viewer tarball: {name}",
        )
        require(not path.is_symlink(), f"Refusing symlink in the viewer tarball: {name}")
        require(
            path.is_file(),
            f"Refusing {name}: the viewer tarball is a flat set of regular files",
        )
        members.append((name, path.read_bytes()))
    require(members, f"Static directory is empty: {static_dir}")
    return members


# Magic, deflate, no flags, mtime 0, XFL 2 (best compression), OS 255 (unknown).
GZIP_HEADER = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff"


def gzip_bytes(data: bytes) -> bytes:
    """Gzip ``data`` at level 9 with the pinned ``GZIP_HEADER``."""
    deflate = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
    body = deflate.compress(data) + deflate.flush()
    trailer = struct.pack("<II", zlib.crc32(data) & 0xFFFFFFFF, len(data) & 0xFFFFFFFF)
    return GZIP_HEADER + body + trailer


def write_tarball(destination: Path, members: list[tuple[str, bytes]], mtime: int) -> None:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, data in members:
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            info.mtime = mtime
            info.mode = 0o644
            info.type = tarfile.REGTYPE
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            archive.addfile(info, io.BytesIO(data))
    payload = gzip_bytes(buffer.getvalue())
    temporary = destination.with_name(destination.name + ".partial")
    try:
        temporary.write_bytes(payload)
        temporary.replace(destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksums(dist_dir: Path, names: list[str]) -> None:
    lines: list[str] = []
    for name in names:
        path = dist_dir / name
        require(path.is_file() and not path.is_symlink(), f"Missing checksum input: {name}")
        lines.append(f"{sha256_file(path)}  {name}\n")
    (dist_dir / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")


def require_dist(dist_dir: Path, version: str) -> None:
    require(
        dist_dir.is_dir() and not dist_dir.is_symlink(),
        f"Missing dist directory: {dist_dir}",
    )
    allowed = set(checksum_names(version)) | {"SHA256SUMS"}
    found: set[str] = set()
    for path in dist_dir.iterdir():
        require(not path.is_symlink(), f"Refusing symlink in dist: {path.name}")
        require(path.is_file(), f"Refusing non-file in dist: {path.name}")
        if path.name == DIST_GITIGNORE:
            continue
        require(path.name in allowed, f"Unexpected file in dist: {path.name}")
        found.add(path.name)
    for name in (wheel_name(version), sdist_name(version)):
        require(name in found, f"Missing {name} in {dist_dir}")


def build(version: str, tag: str, dist_dir: Path, static_dir: Path) -> Path:
    version = require_version(version)
    require(tag == f"v{version}", f"Tag {tag!r} does not match release version {version!r}")
    require_dist(dist_dir, version)
    archive = dist_dir / archive_name(version)
    write_tarball(archive, collect_static(static_dir), archive_mtime())
    write_checksums(dist_dir, checksum_names(version))
    return archive


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Pack the static viewer into livingproof-reporter-viewer-<version>.tar.gz "
            "and write SHA256SUMS for that tarball, the wheel, and the sdist."
        ),
        epilog=(
            "Example: python3 tools/viewer_tarball.py "
            '--version "$VERSION" --tag "$TAG" --dist-dir dist'
        ),
    )
    parser.add_argument("--version", required=True, help="Stable release version X.Y.Z")
    parser.add_argument("--tag", required=True, help="Git tag; must be v<version>")
    parser.add_argument(
        "--dist-dir",
        type=Path,
        required=True,
        help="Directory that already holds the wheel and sdist",
    )
    parser.add_argument(
        "--static-dir",
        type=Path,
        default=DEFAULT_STATIC,
        help="Static viewer directory (default: the checkout's package static files)",
    )
    args = parser.parse_args(argv)
    build(args.version, args.tag, args.dist_dir, args.static_dir)


if __name__ == "__main__":
    main()
