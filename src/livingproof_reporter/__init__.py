# SPDX-License-Identifier: Apache-2.0
"""Living Proof Labs static viewer and loopback server."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("livingproof-reporter")
except PackageNotFoundError:
    __version__ = "0.1.dev0"

__all__ = ["__version__"]
