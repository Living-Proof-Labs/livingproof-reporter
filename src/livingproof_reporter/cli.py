# SPDX-License-Identifier: Apache-2.0
"""Thin Click CLI for the livingproof report plugin."""

import os
from pathlib import Path

import click

from . import __version__
from .assemble import AssembleError, assemble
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


@report.command("assemble")
@click.option(
    "--results-dir",
    "results_dir",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Path to the local results directory containing index.json and runs/.",
)
@click.option(
    "--output",
    "output",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help=(
        "Directory to write. Created if absent. Replaced when empty, when it "
        "holds only a regular .nojekyll file, or when it is a conforming "
        "previous assemble."
    ),
)
def assemble_command(results_dir: Path, output: Path) -> None:
    """Copy the viewer and a results folder into one static directory.

    stdout on success is the resolved OUT path and nothing else. The directory
    also contains an empty .nojekyll file.

    An existing OUT is replaced only when it is empty, when it holds only a
    regular .nojekyll file, or when it has every viewer file, run.schema.json,
    index.json and runs/ and that directory conforms. A regular .nojekyll file
    may sit beside those names. A .nojekyll directory or symlink, a directory
    that holds only other dotfiles, and any other existing directory are left
    unchanged.

    \b
    Exit codes:
    0  success
    1  refused: the results folder does not conform, a path is a symlink,
       the output path climbs through a missing directory, the output path
       ends in .. or has .. after a folder name, OUT holds the current directory, DIR and OUT overlap, OUT is
       not an empty or conforming previous assemble, or a filesystem error
       stopped the write. stderr's
       first line names the reason, then one problem per line.
    2  usage error, as Click reports it (missing flags or a path of the wrong type)

    If the process is killed during the swap, OUT can be missing for a moment.
    A hidden directory named .OUT.assemble-* or .OUT.replaced-* may be left beside it.
    Those directories are safe to delete.

    \b
    Example:
      livingproof report assemble --results-dir DIR --output OUT
    """
    try:
        written = assemble(results_dir, output)
    except AssembleError as exc:
        raise click.ClickException("\n".join([exc.reason, *exc.problems])) from exc
    except OSError as exc:
        raise click.ClickException(
            "\n".join(["Could not write the assembled directory.", str(exc)])
        ) from exc
    click.echo(str(written))


@report.command("versioned")
@click.option(
    "--version",
    "version",
    default=None,
    help="Version directory to publish, for example 1.2.3. "
    "Omit with --github-workflow or --preserve-previous.",
)
@click.option(
    "--output",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="New reports directory. The viewer is written to OUTPUT/<version>/.",
)
@click.option(
    "--results-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Saved results folder to assemble for this version.",
)
@click.option(
    "--viewer-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Already assembled viewer to publish for this version.",
)
@click.option(
    "--keep",
    type=click.IntRange(min=1),
    default=10,
    show_default=True,
    help="Maximum number of newest versions to retain. The site size limit may retain fewer.",
)
@click.option(
    "--previous-site",
    default=None,
    help="URL of the previously published site root, which contains reports/.",
)
@click.option(
    "--previous-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="Local directory containing previously published versioned reports.",
)
@click.option(
    "--github-repository",
    default=None,
    help="owner/repo whose completed default-branch workflow runs provide versioned reports.",
)
@click.option(
    "--github-workflow",
    default=None,
    help="Workflow filename. Publish every saved result of each run under its recorded version.",
)
@click.option(
    "--rolling-viewer",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Existing rolling viewer used for cached results and evaluator views in workflow mode.",
)
@click.option(
    "--compress",
    is_flag=True,
    default=False,
    help="Store large JSON evidence compressed. The browser reads the original data.",
)
@click.option(
    "--compress-rolling",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Also compress large JSON evidence in this rolling viewer, keeping its index.json unchanged.",
)
@click.option(
    "--protect",
    multiple=True,
    metavar="VERSION",
    help="Keep this version regardless of age. Repeat for each version. "
    "Protected versions do not count toward --keep.",
)
@click.option(
    "--max-site-size-mb",
    type=click.FloatRange(min=0, min_open=True),
    default=950,
    show_default=True,
    help="Fail without publishing if the assembled site exceeds this size in MB "
    "(1 MB = 1,000,000 bytes).",
)
@click.option(
    "--compress-above-bytes",
    type=click.IntRange(min=0),
    default=1_000_000,
    show_default=True,
    help="With compression enabled, compress JSON evidence larger than this many bytes. "
    "Run manifests, results, trial summaries, and directly linked files stay uncompressed.",
)
@click.option(
    "--compress-trial-data",
    is_flag=True,
    default=False,
    help="Enable compression and also gzip large trial-data JSON files. "
    "By default trial data remains uncompressed.",
)
@click.option(
    "--site-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Site root whose total size is checked. Defaults to the parent of an output "
    "directory named reports; otherwise the output directory.",
)
@click.option(
    "--preserve-previous",
    is_flag=True,
    default=False,
    help="Carry forward previously published versioned reports without publishing a new "
    "version. Requires --previous-site or --previous-dir.",
)
def versioned_command(
    version: str | None,
    output: Path,
    results_dir: Path | None,
    viewer_dir: Path | None,
    keep: int,
    previous_site: str | None,
    previous_dir: Path | None,
    github_repository: str | None,
    github_workflow: str | None,
    rolling_viewer: Path | None,
    compress: bool,
    compress_rolling: Path | None,
    protect: tuple[str, ...],
    max_site_size_mb: float,
    site_dir: Path | None,
    compress_above_bytes: int,
    compress_trial_data: bool,
    preserve_previous: bool,
) -> None:
    """Publish versioned reports, keeping the newest --keep unprotected versions.

    Earlier versions are copied from the previous site; no verification is rerun.
    Publishing the same version again replaces that version. Pass
    --preserve-previous to carry earlier versions forward without adding a new
    one. The rolling viewer's index.json is not changed.
    """
    from .versioned import VersionedReportError, build_versioned

    if compress_trial_data:
        compress = True

    try:
        if preserve_previous:
            if version is not None:
                raise VersionedReportError("--preserve-previous cannot be combined with --version.")
            if github_repository is not None or github_workflow is not None:
                raise VersionedReportError(
                    "--preserve-previous cannot be combined with "
                    "--github-repository or --github-workflow."
                )
            if rolling_viewer is not None:
                raise VersionedReportError("--rolling-viewer applies only to workflow mode.")
            ctx = click.get_current_context(silent=True)
            if (
                ctx is not None
                and ctx.get_parameter_source("compress_above_bytes")
                is not click.core.ParameterSource.DEFAULT
            ):
                raise VersionedReportError(
                    "--preserve-previous cannot be combined with compression options."
                )
            result = build_versioned(
                version="",
                output=output,
                results_dir=results_dir,
                viewer_dir=viewer_dir,
                keep=keep,
                previous_site=previous_site,
                previous_dir=previous_dir,
                compress=compress,
                compress_rolling=compress_rolling,
                protect=list(protect),
                max_site_size_mb=max_site_size_mb,
                site_dir=site_dir,
                compress_above_bytes=compress_above_bytes,
                compress_trial_data=compress_trial_data,
                preserve_previous=True,
            )
        elif github_repository is not None or github_workflow is not None:
            if not github_repository or not github_workflow:
                raise VersionedReportError(
                    "Provide both --github-repository and --github-workflow."
                )
            if version is not None or results_dir is not None or viewer_dir is not None:
                raise VersionedReportError(
                    "Workflow mode reads versions and results from GitHub; omit --version, "
                    "--results-dir and --viewer-dir."
                )
            if compress_rolling is not None:
                raise VersionedReportError(
                    "In workflow mode, use --compress and --rolling-viewer instead of "
                    "--compress-rolling."
                )
            from .versioned_workflows import build_workflow_versioned

            result = build_workflow_versioned(
                repository=github_repository,
                workflow=github_workflow,
                output=output,
                keep=keep,
                previous_site=previous_site,
                previous_dir=previous_dir,
                rolling_viewer=rolling_viewer,
                compress=compress,
                compress_rolling=compress and rolling_viewer is not None,
                protect=list(protect),
                max_site_size_mb=max_site_size_mb,
                site_dir=site_dir,
                compress_above_bytes=compress_above_bytes,
                compress_trial_data=compress_trial_data,
            )
        else:
            if not version:
                raise VersionedReportError("Provide --version, for example 1.2.3.")
            if rolling_viewer is not None:
                raise VersionedReportError("--rolling-viewer applies only to workflow mode.")
            result = build_versioned(
                version=version,
                output=output,
                results_dir=results_dir,
                viewer_dir=viewer_dir,
                keep=keep,
                previous_site=previous_site,
                previous_dir=previous_dir,
                compress=compress,
                compress_rolling=compress_rolling,
                protect=list(protect),
                max_site_size_mb=max_site_size_mb,
                site_dir=site_dir,
                compress_above_bytes=compress_above_bytes,
                compress_trial_data=compress_trial_data,
            )
    except (VersionedReportError, OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("Retained versions: " + (", ".join(result["retained"]) or "none"))
    if result["pruned"]:
        click.echo("Pruned versions: " + ", ".join(result["pruned"]))
    for item in result.get("pruned_for_size", []):
        click.echo(
            f"Pruned for size: {item['version']} ({item['size_bytes'] / 1_000_000:.2f} MB, "
            f"{item['size_bytes']} bytes)"
        )
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        lines = [
            "### Versioned report publishing",
            "",
            "Retained versions: " + (", ".join(result["retained"]) or "none"),
            "",
        ]
        sized = result.get("pruned_for_size", [])
        if sized:
            lines += [
                f"Pruned to fit within the {max_site_size_mb:g} MB site limit:",
                "",
                *[
                    f"- {item['version']}: {item['size_bytes'] / 1_000_000:.2f} MB"
                    for item in sized
                ],
                "",
            ]
        else:
            lines += ["Pruned for size: none", ""]
        details = result.get("pruning_details", [])
        kept_out = [item for item in details if item["reason"] == "keep"]
        if kept_out:
            lines += [
                "Pruned by --keep: " + ", ".join(item["version"] for item in kept_out),
                "",
            ]
        if details:
            lines += [f"- {item['message']}" for item in details] + [""]
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")


@report.command("enforce-site-size")
@click.option(
    "--site-dir",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Combined site root containing reports/ and any overlays and previews.",
)
@click.option(
    "--overlay",
    "overlays",
    multiple=True,
    default=("scenarios",),
    show_default=True,
    help="Overlay directory relative to the site and to each PR preview. Repeat for more.",
)
@click.option(
    "--max-site-size-mb",
    type=click.FloatRange(min=0, min_open=True),
    default=950,
    show_default=True,
    help="Maximum combined site size in MB (1 MB = 1,000,000 bytes).",
)
@click.option(
    "--compress-trial-data",
    is_flag=True,
    default=False,
    help="If the combined site is too large, compress overlays before pruning versions. "
    "Carried reports are not recompressed.",
)
def enforce_site_size_command(
    site_dir: Path,
    overlays: tuple[str, ...],
    max_site_size_mb: float,
    compress_trial_data: bool,
) -> None:
    """Enforce the size limit on a combined site after adding overlays and previews."""
    from .combined_site import enforce_combined_size

    try:
        enforce_combined_size(
            site_dir,
            overlays=overlays,
            max_site_size_mb=max_site_size_mb,
            compress_trial_data=compress_trial_data,
        )
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
