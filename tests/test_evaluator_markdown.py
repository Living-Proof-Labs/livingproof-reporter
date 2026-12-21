# SPDX-License-Identifier: Apache-2.0
"""Verify safe inline Markdown and linked image outputs in evaluator panels."""

import base64
import json
import os
import shutil
import subprocess
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from livingproof_results import ROLE_EVALUATOR_OUTPUT, ROLE_EVALUATOR_RESULT, RunWriter, save_run

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "markdown_probe.mjs"
PRERENDER = ROOT / "tools" / "printable" / "prerender.mjs"
EVALUATOR_ID = "sample-output-evaluator"

pytestmark = pytest.mark.usefixtures("node")

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+XNo0AAAAASUVORK5CYII="
)
WEBP_1X1 = base64.b64decode("UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAfQ//73v/+BiOh/AAA=")


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    message = "Chrome or Chromium is needed to verify rendered and printable pages"
    if os.environ.get("CI") == "true":
        pytest.fail(message)
    pytest.skip(message)


def _probe(payload: dict) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert done.returncode == 0, done.stdout + "\n" + done.stderr
    return json.loads(done.stdout)


def test_markdown_parser_and_artifact_guards():
    base = f"evaluators/{EVALUATOR_ID}/output/bundle/text/review.md"
    outputs = [
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/bundle/text/media/shot.png",
            "role": ROLE_EVALUATOR_OUTPUT,
            "producer": EVALUATOR_ID,
            "media_type": "image/png",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/bundle/text/media/my shot.png",
            "role": ROLE_EVALUATOR_OUTPUT,
            "producer": EVALUATOR_ID,
            "media_type": "image/png",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/bundle/text/media/vector.svg",
            "role": ROLE_EVALUATOR_OUTPUT,
            "producer": EVALUATOR_ID,
            "media_type": "image/svg+xml",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/bundle/extra.webp",
            "role": ROLE_EVALUATOR_OUTPUT,
            "producer": EVALUATOR_ID,
            "media_type": "application/octet-stream",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/bundle/notes.md",
            "role": ROLE_EVALUATOR_OUTPUT,
            "producer": EVALUATOR_ID,
            "media_type": "text/markdown",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/bundle/page.html",
            "role": ROLE_EVALUATOR_OUTPUT,
            "producer": EVALUATOR_ID,
            "media_type": "text/html",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/bundle/text/media/spoof.html",
            "role": ROLE_EVALUATOR_OUTPUT,
            "producer": EVALUATOR_ID,
            "media_type": "image/png",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/bundle/text/inner.png",
            "role": ROLE_EVALUATOR_OUTPUT,
            "producer": EVALUATOR_ID,
            "media_type": "image/png",
        },
    ]
    source = (
        "# Heading 1\n\n"
        "Paragraph with **bold**, *em*, ~~strike~~, `code`, foo_bar_baz, and \\<b>.\n\n"
        "<script>alert(1)</script> <img src=x onerror=alert(2)>\n\n"
        "- item one\n  - nested\n- item two\n\n"
        "2. second\n3. third\n\n"
        "> quote line\n\n"
        "```text\n<b>literal</b>\n```\n\n"
        "| Col A | Col B |\n| :--- | -: |\n| `x|y` | 2 |\n\n"
        "---\n\n"
        "![Shot](media/shot.png) and **a *b* c and [``x`] y``](https://example.com/code)\n"
    )
    data = _probe(
        {
            "mode": "unit",
            "basePath": base,
            "source": source,
            "outputs": outputs,
            "evaluatorId": EVALUATOR_ID,
            "artifacts": [
                *outputs,
                {
                    "path": "evaluators/other/output/bundle/other.md",
                    "role": ROLE_EVALUATOR_OUTPUT,
                    "producer": "other",
                    "media_type": "text/markdown",
                },
                {
                    "path": f"evaluators/{EVALUATOR_ID}/output/review-instructions.md",
                    "role": "review-instructions",
                    "producer": EVALUATOR_ID,
                    "media_type": "text/markdown",
                },
            ],
            "images": [
                "media/shot.png",
                "media/my%20shot.png",
                "../extra.webp",
                "media/vector.svg",
                "media/spoof.html",
                "media/%2e%2e/inner.png",
                "https://evil.example/pixel.png",
                "data:image/png;base64,AAAA",
                "../other/secret.png",
                "../../../../../../etc/passwd",
            ],
            "links": [
                "https://example.com/report",
                "http://example.com/plain",
                "http:example.com",
                " https://example.com/lead",
                "javascript:alert(1)",
                "data:text/html,<script>alert(1)</script>",
                "https://user:pass@example.com/",
                "../notes.md",
                "../page.html",
                "media/spoof.html",
                "media/vector.svg",
                "../../other/output/file.txt",
            ],
            "relPaths": [
                "media/shot.png",
                "/abs/path.png",
                "media\\shot.png",
                "media/shot.png?x=1",
                "media/shot.png#frag",
                "media/%2fetc/passwd",
                "../../../../../../etc/passwd",
                "media/bad%00.png",
            ],
            "urls": [
                "https://example.com/ok",
                "http://example.com/ok",
                "http:example.com",
                " https://example.com/space",
                "javascript:alert(1)",
                "vbscript:msgbox(1)",
                "data:text/plain,hi",
                "https://alice:secret@example.com/",
            ],
        }
    )
    block_types = [block["type"] for block in data["blocks"]]
    assert block_types == [
        "heading",
        "paragraph",
        "paragraph",
        "list",
        "list",
        "blockquote",
        "code",
        "table",
        "hr",
        "paragraph",
    ]
    assert "foo_bar_baz" in data["blocks"][1]["children"][-1]["text"]
    assert data["blocks"][1]["children"][-1]["text"].endswith("<b>.")
    assert data["blocks"][4]["ordered"] is True
    assert data["blocks"][4]["start"] == 2
    assert data["blocks"][7]["align"] == ["left", "right"]
    assert data["blocks"][7]["rows"][0][0] == [{"type": "code", "text": "x|y"}]
    assert any(child["type"] == "link" for child in data["blocks"][9]["children"])
    assert [
        child["children"] for child in data["blocks"][9]["children"] if child["type"] == "em"
    ] == [[{"type": "text", "text": "b"}]]
    assert data["resolvedImages"] == [
        f"evaluators/{EVALUATOR_ID}/output/bundle/text/media/shot.png",
        f"evaluators/{EVALUATOR_ID}/output/bundle/text/media/my shot.png",
        f"evaluators/{EVALUATOR_ID}/output/bundle/extra.webp",
        None,
        None,
        f"evaluators/{EVALUATOR_ID}/output/bundle/text/inner.png",
        None,
        None,
        None,
        None,
    ]
    assert data["resolvedLinks"] == [
        {"kind": "external", "href": "https://example.com/report"},
        {"kind": "external", "href": "http://example.com/plain"},
        None,
        None,
        None,
        None,
        None,
        {"kind": "artifact", "path": f"evaluators/{EVALUATOR_ID}/output/bundle/notes.md"},
        None,
        None,
        None,
        None,
    ]
    assert (
        data["relativePaths"][0] == f"evaluators/{EVALUATOR_ID}/output/bundle/text/media/shot.png"
    )
    assert all(path is None for path in data["relativePaths"][1:])
    assert data["externalUrls"] == [
        "https://example.com/ok",
        "http://example.com/ok",
        None,
        None,
        None,
        None,
        None,
        None,
    ]
    assert data["markdownFlags"] == [
        False,
        False,
        False,
        False,
        True,
        False,
        False,
        False,
        False,
        False,
    ]
    assert data["rasterFlags"][:4] == [True, True, False, True]
    assert data["rasterFlags"][6] is False  # spoofed media_type on .html
    assert data["imageOutputFlags"][:4] == [True, True, True, True]


def test_markdown_parser_handles_adversarial_markers_quickly():
    distinct_ticks = "".join(("`" * k) + "a" for k in range(1, 720))
    depth7_ticks = "**" + "*" + "~~" + "__" + "_" + "[" + distinct_ticks + "]()" + "_"
    single_table_ticks = "| a | " + distinct_ticks + " |\n| --- | --- |\n| 1 | 2 |"
    for source in (
        "[" * 80000,
        "[a " * 25000,
        ("*" * 10000) + ("_a " * 5000) + ("**open " * 5000),
        "- a\n" + ("\n" * 50000) + "  b\n",
        distinct_ticks,
        depth7_ticks,
        single_table_ticks,
    ):
        data = _probe({"mode": "unit", "basePath": "a/b.md", "source": source})
        assert data["elapsedMs"] < 500
        assert len(data["blocks"]) >= 1


def test_markdown_table_trailing_escaped_backslash_and_mime_guards():
    table = "| Path | Note |\n| --- | --- |\n| `a\\\\` | ok |"
    parsed = _probe({"mode": "unit", "basePath": "a/b.md", "source": table})
    block = parsed["blocks"][0]
    assert block["type"] == "table"
    assert len(block["rows"]) == 1
    assert len(block["rows"][0]) == 2

    # Ensure trailing escaped backslash before closing pipe stays intact.
    escaped_table = "| Left | Right |\n| --- | --- |\n| one | two\\\\|"
    parsed_escaped = _probe({"mode": "unit", "basePath": "a/b.md", "source": escaped_table})
    row = parsed_escaped["blocks"][0]["rows"][0]
    assert len(row) == 2
    assert row[1] == [{"type": "text", "text": "two\\"}]

    artifacts = [
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/spoof.html",
            "role": "evaluator-output",
            "producer": EVALUATOR_ID,
            "media_type": "image/png",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/spoof.svg",
            "role": "evaluator-output",
            "producer": EVALUATOR_ID,
            "media_type": "image/png",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/diagram.svg",
            "role": "evaluator-output",
            "producer": EVALUATOR_ID,
            "media_type": "image/svg+xml",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/transform.bin",
            "role": "evaluator-output",
            "producer": EVALUATOR_ID,
            "media_type": "application/xslt+xml",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/math.bin",
            "role": "evaluator-output",
            "producer": EVALUATOR_ID,
            "media_type": "application/mathml+xml",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/notes.md",
            "role": "evaluator-output",
            "producer": EVALUATOR_ID,
            "media_type": "TEXT/MARKDOWN; charset=utf-8",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/notes-x.md",
            "role": "evaluator-output",
            "producer": EVALUATOR_ID,
            "media_type": "text/x-markdown",
        },
        {
            "path": f"evaluators/{EVALUATOR_ID}/output/plain.md",
            "role": "evaluator-output",
            "producer": EVALUATOR_ID,
            "media_type": "text/plain",
        },
    ]
    flags = _probe(
        {
            "mode": "unit",
            "basePath": "a/b.md",
            "evaluatorId": EVALUATOR_ID,
            "artifacts": artifacts,
        }
    )
    assert flags["imageOutputFlags"] == [
        False,
        False,
        True,
        False,
        False,
        False,
        False,
        False,
    ]
    assert flags["linkableFlags"] == [
        False,
        False,
        False,
        False,
        False,
        True,
        True,
        True,
    ]
    assert flags["markdownFlags"] == [
        False,
        False,
        False,
        False,
        False,
        True,
        True,
        False,
    ]


def _write_run_with_markdown(store: Path, work: Path, src: Path, run_id: str) -> None:
    prefix = f"evaluators/{EVALUATOR_ID}"
    result_path = src / "result.json"
    src.mkdir(parents=True, exist_ok=True)
    result_path.write_text(
        json.dumps(
            {
                "format": "livingproof-evaluator-result/2.0.0",
                "evaluator": {
                    "id": EVALUATOR_ID,
                    "version": "1.0.0",
                    "execution": "deterministic",
                    "display_name": "Sample Evaluator",
                    "publisher": "Living Proof Labs",
                },
                "inputs": [],
                "timestamps": {
                    "started_at": "2026-12-19T00:00:00Z",
                    "completed_at": "2026-12-19T00:00:00Z",
                },
                "descriptor": {
                    "title": "Sample Evaluator",
                    "purpose": "Synthetic evaluator output for viewer testing.",
                    "version": "1.0.0",
                    "kind": "Observation",
                    "source": "Living Proof Labs",
                    "tier": "observation",
                    "findings": [],
                    "details_copy": "Plain text summary.",
                    "facts": [{"state": "setting", "label": "Mode", "detail": "sample"}],
                },
            }
        ),
        encoding="utf-8",
    )
    bundle_dir = src / "bundle"
    (bundle_dir / "text" / "media").mkdir(parents=True)
    review_md = bundle_dir / "text" / "review.md"
    review_md.write_text(
        "# Output Notes\n\n"
        "Observed **steady gait** with `run_sha256_ok`.\n\n"
        "Raw HTML stays text: <script>alert(1)</script> <img src=x onerror=alert(2)>\n\n"
        "![Annotation](media/snapshot.png)\n\n"
        "[![Linked](media/snapshot.png)](https://example.com/linked)\n\n"
        "![External pixel](https://evil.example/track.png)\n\n"
        "![Vector](media/diagram.svg)\n\n"
        "[Safe link](https://example.com/details) and [Bad link](javascript:alert(3))\n\n"
        "> Quoted observation\n\n"
        "| Check | Value |\n| :--- | ---: |\n| `a|b` | 0.12 m |\n\n"
        "```text\n<b>not html</b>\n```\n",
        encoding="utf-8",
    )
    shot = bundle_dir / "text" / "media" / "snapshot.png"
    shot.write_bytes(PNG_1X1)
    vector = bundle_dir / "text" / "media" / "diagram.svg"
    vector.write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")
    extra_webp = bundle_dir / "extra.webp"
    extra_webp.write_bytes(WEBP_1X1)
    big_md = bundle_dir / "text" / "oversized.md"
    big_md.write_text("# Huge\n\n" + ("a" * (257 * 1024)), encoding="utf-8")

    writer = RunWriter(work, run_id=run_id)
    writer.add_file(
        result_path,
        ROLE_EVALUATOR_RESULT,
        title="Sample Evaluator result",
        description="Synthetic result.",
        producer=EVALUATOR_ID,
        dest=f"{prefix}/result.json",
    )
    writer.add_file(
        review_md,
        ROLE_EVALUATOR_OUTPUT,
        title="review.md",
        description="Sample Markdown output.",
        producer=EVALUATOR_ID,
        dest=f"{prefix}/output/bundle/text/review.md",
    )
    writer.add_file(
        shot,
        ROLE_EVALUATOR_OUTPUT,
        title="snapshot.png",
        description="Annotated frame.",
        producer=EVALUATOR_ID,
        dest=f"{prefix}/output/bundle/text/media/snapshot.png",
    )
    writer.add_file(
        vector,
        ROLE_EVALUATOR_OUTPUT,
        title="diagram.svg",
        description="Vector file.",
        producer=EVALUATOR_ID,
        dest=f"{prefix}/output/bundle/text/media/diagram.svg",
    )
    writer.add_file(
        extra_webp,
        ROLE_EVALUATOR_OUTPUT,
        title="extra.webp",
        description="Additional WebP frame.",
        producer=EVALUATOR_ID,
        dest=f"{prefix}/output/bundle/extra.webp",
    )
    writer.add_file(
        big_md,
        ROLE_EVALUATOR_OUTPUT,
        title="oversized.md",
        description="Oversized Markdown file.",
        producer=EVALUATOR_ID,
        dest=f"{prefix}/output/bundle/text/oversized.md",
    )
    writer.add_evaluator(
        EVALUATOR_ID,
        title="Sample Evaluator",
        version="1.0.0",
        verdict="PASS",
        grading="none",
        result_format="livingproof-evaluator-result/2.0.0",
    )
    writer.finish(trial="md-test", verdict="PASS", started_at="2026-12-19T00:00:00Z")
    save_run(store, work)


def test_inline_markdown_and_images_on_live_and_printable_pages(tmp_path):
    chrome = _chrome()
    run_id = "01a29000-0000-7000-8000-000000000090"
    results_dir = tmp_path / "results"
    _write_run_with_markdown(results_dir, tmp_path / "work", tmp_path / "src", run_id)
    source_bytes = {
        p.relative_to(results_dir): p.read_bytes()
        for p in (results_dir / "runs" / run_id).rglob("*")
        if p.is_file()
    }
    report_dir = tmp_path / "report"
    assemble(results_dir, report_dir)
    for rel, raw in source_bytes.items():
        assert (report_dir / rel).read_bytes() == raw

    prerender = subprocess.run(
        ["node", str(PRERENDER), "--report", str(report_dir), "--chrome", chrome],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert prerender.returncode == 0, prerender.stdout + "\n" + prerender.stderr

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(_QuietHandler, directory=str(report_dir))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        result = _probe(
            {
                "mode": "browser",
                "chrome": chrome,
                "live": [
                    {"url": f"{host}index.html#run={run_id}", "width": 1200},
                    {"url": f"{host}index.html#run={run_id}", "width": 390},
                ],
                "static": [f"{host}print/{run_id}/index.html"],
            }
        )
    finally:
        server.shutdown()

    for view in result["live"]:
        assert view["before"]["collapsedAtRest"] is True
        assert view["after"]["scrollWidth"] <= view["after"]["innerWidth"]
        panel = view["after"]["panels"][0]
        assert len(panel["mdSections"]) == 2
        md = panel["mdSections"][0]
        assert md["title"] == "review.md"
        assert md["originalHref"].endswith("bundle/text/review.md")
        assert md["headings"] == [{"tag": "H5", "cls": "md-h1", "text": "Output Notes"}]
        assert md["injectedScripts"] == 0
        assert md["rawHtmlImgs"] == 0
        assert md["nestedAnchors"] == 0
        assert "<script>alert(1)</script>" in md["textContent"]
        assert md["errors"] == []
        assert len(md["images"]) == 2
        assert md["images"][0]["src"].endswith("bundle/text/media/snapshot.png")
        assert md["images"][0]["naturalWidth"] == 1
        assert md["omitted"] == ["[Image omitted: External pixel]", "[Image omitted: Vector]"]
        assert any(
            link["href"] == "https://example.com/details"
            and link["rel"] == "noopener noreferrer"
            and link["target"] == "_blank"
            for link in md["links"]
        )
        assert not any((link["href"] or "").startswith("javascript:") for link in md["links"])
        assert md["codeBlocks"] == ["<b>not html</b>"]
        assert md["tableHeaders"] == [
            {"text": "Check", "cls": "md-align-left"},
            {"text": "Value", "cls": "md-align-right"},
        ]
        assert md["tableCells"][0]["text"] == "a|b"
        assert md["blockquotes"] == ["Quoted observation"]
        # Snapshot image is already rendered inline; extra.webp and diagram.svg remain in Outputs.
        # Only safe linkable raster outputs get direct Original file links.
        outputs_by_name = {Path(fig["imgSrc"]).name: fig for fig in panel["outputFigures"]}
        assert "snapshot.png" not in outputs_by_name
        assert (
            outputs_by_name["extra.webp"]["originalHref"] == outputs_by_name["extra.webp"]["imgSrc"]
        )
        assert "diagram.svg" in outputs_by_name
        assert outputs_by_name["diagram.svg"]["originalHref"] is None
        oversized = panel["mdSections"][1]
        assert oversized["title"] == "oversized.md"
        assert oversized["originalHref"].endswith("bundle/text/oversized.md")
        assert len(oversized["notes"]) == 1

    printed = result["static"][0]
    assert printed["scripts"] == 0
    assert printed["frames"] == 0
    printed_md = printed["panels"][0]["mdSections"][0]
    assert printed_md["injectedScripts"] == 0
    assert printed_md["nestedAnchors"] == 0
    assert printed_md["headings"] == [{"tag": "H5", "cls": "md-h1", "text": "Output Notes"}]
    assert printed_md["images"][0]["src"].startswith("../../runs/")
    assert printed_md["originalHref"].startswith("../../runs/")
    assert printed_md["omitted"] == ["[Image omitted: External pixel]", "[Image omitted: Vector]"]
