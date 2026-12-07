# SPDX-License-Identifier: Apache-2.0
"""Thin Click CLI for the livingproof report plugin."""

from pathlib import Path

import click

from . import __version__
from .server import ReporterConfigError, create_server


@click.group(name="report")
@click.version_option(version=__version__, prog_name="livingproof-reporter")
def report():
    """View saved verification results in a browser."""


@report.command("serve")
@click.option(
    "--results-dir",
    "results_dir",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Path to the local results directory containing index.json and runs/.",
)
@click.option(
    "--host",
    default="127.0.0.1",
    show_default=True,
    help="Loopback address to bind (127.0.0.1, ::1, or localhost).",
)
@click.option(
    "--port",
    default=8000,
    show_default=True,
    type=click.IntRange(0, 65535),
    help="TCP port to listen on (0 selects an ephemeral port).",
)
def serve_command(results_dir: Path, host: str, port: int):
    """Serve the static viewer and a local results directory over loopback HTTP."""
    try:
        server = create_server(results_dir=results_dir, host=host, port=port)
    except (ReporterConfigError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    bound_host, bound_port = server.server_address[:2]
    click.echo(f"Serving {results_dir.resolve()} at http://{bound_host}:{bound_port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
