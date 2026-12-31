# SPDX-License-Identifier: Apache-2.0
"""Render versioned report examples from fixture runs into the manual."""

from __future__ import annotations

import gzip
import html
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar
from urllib.parse import unquote, urlsplit

from livingproof_results import rebuild_index

ROOT = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[1]
VERSIONS = [
    ("1.0.0", "pass"),
    ("1.1.0", "fail"),
    ("1.2.0", "advisory"),
    ("1.3.0", "pass"),
]


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): digest(p.read_bytes())
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def make_fixtures(work: Path) -> dict[str, Path]:
    result = {}
    for version, fixture in VERSIONS:
        source = work / "fixtures" / version
        shutil.copytree(ROOT / "fixtures/system-test" / fixture, source)
        for run in sorted((source / "runs").iterdir()):
            manifest_path = run / "run.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            additions = {
                "evidence-manifest/trials/demo/trial.json": json.dumps(
                    {
                        "trial": "demo",
                        "version": version,
                        "verdict": manifest["verdict"],
                        "observations": list(range(160000)),
                    }
                ).encode(),
                "observation/demo-samples.json": json.dumps(
                    {"version": version, "samples": list(range(160000))}
                ).encode(),
            }
            for name, data in additions.items():
                path = run / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                manifest["artifacts"].append(
                    {
                        "path": name,
                        "sha256": digest(data),
                        "media_type": "application/json",
                        "size_bytes": len(data),
                        "title": name,
                        "description": "Additional generated data for the versioned report example.",
                        "role": "file",
                        "producer": "verifier",
                    }
                )
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        rebuild_index(source)
        result[version] = source
    return result


def cli(*args: object, cwd: Path) -> str:
    binary = Path(sys.executable).parent / "livingproof-reporter"
    command = [str(binary), *(str(a) for a in args)]
    completed = subprocess.run(command, cwd=cwd, text=True, capture_output=True, check=False)
    if completed.returncode:
        raise RuntimeError(f"{shlex.join(command)} failed:\n{completed.stdout}\n{completed.stderr}")
    return completed.stdout


def retry_demo(output: Path, work: Path) -> list[dict]:
    """Republish over HTTP while a local server injects carry-forward failures."""
    source = output / "two-versions"
    before = tree(source / "reports/1.0.0")
    target = "/reports/1.0.0/index.json"
    results = []
    cases = [
        ("temporary", False, 503),
        ("persistent", True, 503),
        ("rate-limit-temporary", False, 429),
        ("rate-limit-persistent", True, 429),
    ]
    for name, persistent, status in cases:
        statuses: list[int] = []

        class Handler(SimpleHTTPRequestHandler):
            persistent = False
            status = 503
            statuses: ClassVar[list[int]] = []

            def log_message(self, format, *args):
                pass

            def do_GET(self):
                path = urlsplit(self.path).path
                if path == target and (self.persistent or not self.statuses):
                    self.statuses.append(self.status)
                    if self.status == 429:
                        self.send_response(429)
                        self.send_header("Retry-After", "1")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                    else:
                        self.send_error(self.status)
                    return
                if path == target:
                    self.statuses.append(200)
                super().do_GET()

        Handler.persistent = persistent  # type: ignore[attr-defined]
        Handler.status = status  # type: ignore[attr-defined]
        Handler.statuses = statuses  # type: ignore[attr-defined]
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(source)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        destination = (
            output / ("retry" if name == "temporary" else name) / "reports"
            if not persistent
            else work / name / "reports"
        )
        command = [
            str(Path(sys.executable).parent / "livingproof-reporter"),
            "versioned",
            "--version",
            "1.2.0",
            "--results-dir",
            str(ROOT / "fixtures/system-test/pass"),
            "--output",
            str(destination),
            "--previous-site",
            f"http://127.0.0.1:{server.server_address[1]}/",
            "--compress",
        ]
        started = time.monotonic()
        try:
            completed = subprocess.run(
                command, cwd=work, text=True, capture_output=True, check=False
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
        elapsed = time.monotonic() - started
        if persistent:
            assert completed.returncode != 0
            assert f"HTTP {status}" in completed.stderr and "Could not read" in completed.stderr
            assert not destination.exists()
            assert statuses == [status] * (6 if status == 429 else 5)
            error = completed.stderr.strip().replace(
                f"http://127.0.0.1:{server.server_address[1]}", "http://previous-site"
            )
        else:
            if completed.returncode:
                raise RuntimeError(completed.stdout + "\n" + completed.stderr)
            assert statuses == [status, 200]
            assert tree(destination / "1.0.0") == before
            # Only the carried-forward reports are part of this example.
            (destination.parent / "404.html").unlink(missing_ok=True)
            error = ""
        assert tree(source / "reports/1.0.0") == before
        results.append(
            {
                "case": name,
                "file": target,
                "responses": statuses,
                "exit_code": completed.returncode,
                "seconds": round(elapsed, 2),
                "output_created": destination.exists(),
                "error": error,
            }
        )
    return results


def build(output: Path) -> None:
    output = output.resolve()
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    records = []
    with tempfile.TemporaryDirectory(prefix="versioned-report-demo-") as temporary:
        work = Path(temporary)
        fixtures = make_fixtures(work)

        def sequence(
            name: str,
            count: int,
            keep: int,
            protect: list[str],
            compress_trial_data: bool = False,
            budget: float | None = None,
        ) -> None:
            case = output / name
            case.mkdir()
            previous = None
            rolling = None
            before: dict[str, str] = {}
            for step, (version, _) in enumerate(VERSIONS[:count]):
                site = work / name / str(step)
                rolling = site / "docs/reports"
                cli(
                    "assemble",
                    "--results-dir",
                    fixtures[version],
                    "--output",
                    rolling,
                    cwd=work,
                )
                before = tree(rolling)
                args: list[object] = [
                    "versioned",
                    "--version",
                    version,
                    "--viewer-dir",
                    rolling,
                    "--output",
                    site / "reports",
                    "--site-dir",
                    site,
                    "--keep",
                    str(keep),
                    "--compress",
                    "--compress-rolling",
                    rolling,
                ]
                if compress_trial_data:
                    args.append("--compress-trial-data")
                if budget is not None and step == count - 1:
                    args += ["--max-site-size-mb", str(budget)]
                if previous is not None:
                    args += ["--previous-dir", previous / "reports"]
                for protected in protect:
                    args += ["--protect", protected]
                cli(*args, cwd=work)
                after = tree(rolling)
                assert before["index.json"] == after["index.json"]
                previous = site
            assert previous is not None and rolling is not None
            shutil.copytree(previous / "reports", case / "reports")
            shutil.copytree(previous / "docs", case / "docs")
            error_page = (previous / "404.html").read_text(encoding="utf-8")
            # Give browsers without JavaScript a link that stays inside this manual.
            error_page = error_page.replace(
                'id="livingproof-versioned-reports-link" href="/reports/"',
                'id="livingproof-versioned-reports-link" href="reports/index.html"',
            )
            (case / "404.html").write_text(error_page, encoding="utf-8")

            catalog = json.loads((case / "reports/index.json").read_text(encoding="utf-8"))
            retained = sorted(catalog["versions"])
            actual = sorted(p.name for p in (case / "reports").iterdir() if p.is_dir())
            assert retained == actual
            evidence_links = {}
            for version in [None, *retained]:
                viewer = case / ("docs/reports" if version is None else f"reports/{version}")
                source = fixtures[VERSIONS[count - 1][0] if version is None else version]
                evidence = json.loads(
                    (viewer / "evidence-manifest.json").read_text(encoding="utf-8")
                )
                assert evidence["files"]
                for path in sorted((source / "runs").rglob("*")):
                    if not path.is_file():
                        continue
                    relative = path.relative_to(source).as_posix()
                    original = path.read_bytes()
                    entry = evidence["files"].get(relative)
                    if entry:
                        assert not (viewer / relative).exists()
                        stored = (viewer / unquote(entry["stored"])).read_bytes()
                        assert entry["path"] == relative
                        assert len(stored) == entry["stored_size_bytes"]
                        assert digest(stored) == entry["stored_sha256"]
                        assert gzip.decompress(stored) == original
                        assert len(original) == entry["size_bytes"]
                        assert digest(original) == entry["sha256"]
                    else:
                        assert (viewer / relative).read_bytes() == original
                run_id = json.loads((source / "index.json").read_text())["runs"][0]["id"]
                trial = f"runs/{run_id}/evidence-manifest/trials/demo/trial.json"
                assert (trial in evidence["files"]) == compress_trial_data
                if version is not None:
                    run_id = json.loads((viewer / "index.json").read_text())["runs"][0]["id"]
                    evidence_links[version] = f"runs/{run_id}"

            records.append(
                {
                    "case": name,
                    "published": [v for v, _ in VERSIONS[:count]],
                    "keep": keep,
                    "size_budget_mb": budget,
                    "pruned_for_size": catalog.get("pruned_for_size", []),
                    "compress_trial_data": compress_trial_data,
                    "protect": protect,
                    "retained": retained,
                    "pruned": [v for v, _ in VERSIONS[:count] if v not in retained],
                    "rolling_index_sha256_before": before["index.json"],
                    "rolling_index_sha256_after": digest(
                        (case / "docs/reports/index.json").read_bytes()
                    ),
                    "runs": evidence_links,
                }
            )

        sequence("two-versions", 2, 10, [])
        sequence("pruned", 4, 2, [])
        sequence("protected", 4, 2, ["1.0.0"])
        sequence("compressed-trials", 2, 10, [], compress_trial_data=True)
        reference = output / "protected"
        reference_size = sum(f.stat().st_size for f in reference.rglob("*") if f.is_file())
        older_size = sum(
            f.stat().st_size for f in (reference / "reports/1.2.0").rglob("*") if f.is_file()
        )
        sequence(
            "size-budget",
            4,
            4,
            ["1.0.0"],
            budget=(reference_size - older_size // 2) / 1_000_000,
        )

    expected = {
        "two-versions": ["1.0.0", "1.1.0"],
        "pruned": ["1.2.0", "1.3.0"],
        "protected": ["1.0.0", "1.2.0", "1.3.0"],
        "compressed-trials": ["1.0.0", "1.1.0"],
        "size-budget": ["1.0.0", "1.3.0"],
    }
    assert {r["case"]: r["retained"] for r in records} == expected
    # Pages serves only the manual's root 404 page. Preserve the manual's
    # content for unrelated missing pages.
    manual_error = output.parent / "404.html"
    if manual_error.is_file():
        from livingproof_reporter.not_found import prepare_not_found

        data = prepare_not_found(output.parent, output / "pruned" / "reports")
        text = data.decode("utf-8")
        relative = (output / "pruned" / "reports").relative_to(output.parent).as_posix()
        text = text.replace(
            f'id="livingproof-versioned-reports-link" href="/{relative}/"',
            f'id="livingproof-versioned-reports-link" href="/livingproof-reporter/{relative}/index.html"',
        )
        manual_error.write_text(text, encoding="utf-8")

    for record in records:
        if not record["pruned"]:
            continue
        case = output / record["case"]
        version = record["pruned"][0]
        text = (case / "404.html").read_text(encoding="utf-8")
        original = "var path=location.pathname;"
        assert original in text
        # Render the same generated page at a directly accessible URL, which
        # works in pull request previews where Pages serves the main site's 404.
        text = text.replace(
            original,
            'var path=location.pathname.replace(/[^/]*$/,"")+"reports/' + version + '/";',
            1,
        )
        (case / "pruned-page-preview.html").write_text(text, encoding="utf-8")

    with tempfile.TemporaryDirectory(prefix="versioned-report-retry-demo-") as temporary:
        retries = retry_demo(output, Path(temporary))
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True, check=True
    ).stdout.strip()
    data = {"checked_out_commit": commit, "cases": records, "carry_forward_retries": retries}
    (output / "proof.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    titles = {
        "two-versions": "Two consecutive versions",
        "pruned": "Pruning with --keep 2",
        "protected": "Protecting an older version with --protect 1.0.0",
        "compressed-trials": "Optional compressed trial data with --compress-trial-data",
        "size-budget": "Pruning older versions to fit the site size limit",
    }
    sections = []
    for record in records:
        name = record["case"]
        command = (
            "livingproof-reporter versioned --version <version> --viewer-dir "
            f"<site>/docs/reports --output <site>/reports --keep {record['keep']} "
            "--compress --compress-rolling <site>/docs/reports"
        )
        if record["compress_trial_data"]:
            command += " --compress-trial-data"
        if record["size_budget_mb"] is not None:
            command += f" --max-site-size-mb {record['size_budget_mb']:g}"
        for protected in record["protect"]:
            command += f" --protect {protected}"
        rows = []
        for version in record["published"]:
            if version in record["retained"]:
                base = f"{name}/reports/{version}"
                run = record["runs"][version]
                status = "Protected" if version in record["protect"] else "Retained"
                evidence = json.loads(
                    (output / base / "evidence-manifest.json").read_text(encoding="utf-8")
                )
                trial_path = f"{run}/evidence-manifest/trials/demo/trial.json"
                trial_entry = evidence["files"].get(trial_path)
                if trial_entry:
                    trial_link = f'<a href="{base}/{trial_entry["stored"]}">trial.json (gzip)</a>'
                else:
                    trial_link = f'<a href="{base}/{trial_path}">trial.json</a>'
                rows.append(
                    f'<tr><td><a href="{base}/index.html">/reports/{version}/</a></td>'
                    f"<td>{status}</td>"
                    f'<td><a href="{base}/{run}/run.json">run.json</a> · '
                    f"{trial_link}"
                    f' · <a href="{base}/evidence-manifest.json">evidence-manifest.json</a></td></tr>'
                )
            else:
                sized = {item["version"] for item in record["pruned_for_size"]}
                status = "Pruned for size" if version in sized else "Pruned"
                rows.append(
                    f'<tr><td><a class="pruned-version" href="{name}/reports/{version}/">'
                    f"/reports/{version}/</a></td><td>{status}</td><td>—</td></tr>"
                )
        sections.append(
            f'<section id="{name}"><h2>{titles[name]}</h2>'
            f"<pre><code>{html.escape(command)}</code></pre>"
            "<p>Published in order: "
            + ", ".join(record["published"])
            + f'. <a href="{name}/reports/index.html">Version list</a> · '
            f'<a href="{name}/reports/index.json">Retention catalog</a>'
            + (
                f' · <a href="{name}/pruned-page-preview.html">Preview the page for a pruned version</a>'
                if record["pruned"]
                else ""
            )
            + "</p>"
            + (
                "<p>Pruned version links return HTTP 404 on the published manual, using its "
                "site-level 404 page. GitHub Pages uses the main manual's 404 page for pull "
                "request previews too, so the preview link shows that page directly.</p>"
                if record["pruned"]
                else ""
            )
            + "<table><thead><tr><th>Version</th><th>Result</th><th>Evidence</th></tr></thead>"
            + "<tbody>"
            + "".join(rows)
            + "</tbody></table>"
            + f'<p>Rolling viewer: <a href="{name}/docs/reports/index.html">index.html</a> · '
            f'<a href="{name}/docs/reports/index.json">index.json</a>. '
            "The rolling index is unchanged before and after publishing "
            f"(SHA-256 <code>{record['rolling_index_sha256_after']}</code>).</p></section>"
        )
    retry_rows = []
    labels = {
        "temporary": "Temporary 503",
        "persistent": "Persistent 503",
        "rate-limit-temporary": "Temporary 429 (Retry-After: 1)",
        "rate-limit-persistent": "Persistent 429 (Retry-After: 1)",
    }
    for retry in retries:
        name = retry["case"]
        if retry["exit_code"] == 0:
            folder = "retry" if name == "temporary" else name
            outcome = (
                f'<a href="{folder}/reports/1.0.0/index.html">/reports/1.0.0/</a> carried forward; '
                "every file matches the previous publication."
            )
        else:
            outcome = (
                "Publication failed and no output was created. Previous reports are unchanged."
            )
        retry_rows.append(
            f"<tr><td>{labels[name]}</td>"
            f"<td>{' → '.join(str(code) for code in retry['responses'])}</td>"
            f"<td>{retry['exit_code']}</td><td>{retry['seconds']}</td><td>{outcome}</td></tr>"
        )
    sections.insert(
        0,
        '<section id="carry-forward-retries"><h2>Retrying when the previous site is unavailable</h2>'
        "<p>A local server provided the previous site and returned errors for "
        "<code>/reports/1.0.0/index.json</code>. The reporter makes up to five attempts "
        "for server errors and up to six for rate limiting. It honors Retry-After, "
        "up to 60 seconds, and otherwise uses exponential backoff with jitter.</p>"
        "<p>Carry-forward downloads use up to eight concurrent requests. After a 429, "
        "all downloads from that site wait for the same cooldown and continue with at most "
        "two concurrent requests.</p>"
        "<table><thead><tr><th>Case</th><th>HTTP responses</th><th>Exit code</th>"
        "<th>Seconds</th><th>Result</th></tr></thead><tbody>"
        + "".join(retry_rows)
        + "</tbody></table><pre><code>"
        + html.escape("\n".join(r["error"] for r in retries if r["error"]))
        + "</code></pre></section>",
    )
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Versioned report publishing example</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;"
        "padding:0 1rem;line-height:1.5}table{border-collapse:collapse;width:100%}"
        "th,td{border:1px solid #bbb;padding:.5rem;text-align:left}"
        "pre{overflow:auto;padding:1rem;background:#f3f3f3}code{overflow-wrap:anywhere}"
        "section{margin-top:3rem}</style></head><body>"
        "<h1>Versioned report publishing example</h1>"
        f"<p>Built from livingproof-reporter checkout <code>{html.escape(commit)}</code> "
        "using fixture runs. Each copy adds a generated trial data file and another JSON evidence "
        "file larger than 1,000,000 bytes to show which files remain uncompressed and which "
        'are compressed. <a href="proof.json">Verification data</a>.</p>'
        + "".join(sections)
        + "</body></html>\n"
    )
    (output / "index.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    build(
        Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "artifacts/manual/html/versioned-reports"
    )
