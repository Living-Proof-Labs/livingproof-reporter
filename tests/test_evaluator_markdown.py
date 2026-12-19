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
EVALUATOR_ID = "human-review-0123456789abcdef0123456789abcdef"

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
    ]
    source = (
        "# Heading 1\n\n"
        "Paragraph with **bold**, *em*, ~~strike~~, `code`, and foo_bar_baz.\n\n"
        "<script>alert(1)</script> <img src=x onerror=alert(2)>\n\n"
        "- item one\n  - nested\n- item two\n\n"
        "2. second\n3. third\n\n"
        "> quote line\n\n"
        "```text\n<b>literal</b>\n```\n\n"
        "| Col A | Col B |\n| :--- | ---: |\n| 1 | 2 |\n\n"
        "---\n\n"
        "![Shot](media/shot.png)\n"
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
                "https://evil.example/pixel.png",
                "data:image/png;base64,AAAA",
                "../other/secret.png",
                "media/%2e%2e/notes.md",
            ],
            "links": [
                "https://example.com/report",
                "http://example.com/plain",
                "javascript:alert(1)",
                "data:text/html,<script>alert(1)</script>",
                "https://user:pass@example.com/",
                "../notes.md",
                "../page.html",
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
    assert data["blocks"][1]["children"][-1]["text"].endswith("foo_bar_baz.")
    assert data["blocks"][4]["ordered"] is True
    assert data["blocks"][4]["start"] == 2
    assert data["blocks"][7]["align"] == ["left", "right"]
    assert data["resolvedImages"] == [
        f"evaluators/{EVALUATOR_ID}/output/bundle/text/media/shot.png",
        f"evaluators/{EVALUATOR_ID}/output/bundle/text/media/my shot.png",
        f"evaluators/{EVALUATOR_ID}/output/bundle/extra.webp",
        None,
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
        {"kind": "artifact", "path": f"evaluators/{EVALUATOR_ID}/output/bundle/notes.md"},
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
    ]
    assert data["markdownFlags"] == [False, False, False, False, True, False, False, False]
    assert data["rasterFlags"][:4] == [True, True, False, True]
    assert data["imageOutputFlags"][:4] == [True, True, True, True]


def test_markdown_parser_handles_adversarial_markers_quickly():
    adversarial = ("*" * 2000) + ("_a " * 1000) + ("**open " * 1000) + ("[" * 1000)
    data = _probe({"mode": "unit", "basePath": "a/b.md", "source": adversarial})
    assert data["elapsedMs"] < 500
    assert len(data["blocks"]) == 1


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
                    "display_name": "reviewer + ChatGPT",
                    "publisher": "Living Proof Labs",
                },
                "inputs": [],
                "timestamps": {
                    "started_at": "2026-12-19T00:00:00Z",
                    "completed_at": "2026-12-19T00:00:00Z",
                },
                "descriptor": {
                    "title": "reviewer + ChatGPT",
                    "purpose": "Human evaluation of the saved run; does not grade the run.",
                    "version": "1.0.0",
                    "kind": "Human review",
                    "source": "Living Proof Labs",
                    "tier": "observation",
                    "findings": [],
                    "details_copy": "Plain text rationale summary.",
                    "facts": [
                        {"state": "setting", "label": "GitHub submitter", "detail": "reviewer"}
                    ],
                },
            }
        ),
        encoding="utf-8",
    )
    bundle_dir = src / "bundle"
    (bundle_dir / "text" / "media").mkdir(parents=True)
    review_md = bundle_dir / "text" / "review.md"
    review_md.write_text(
        "# Review Notes\n\n"
        "Observed **steady gait** with `run_sha256_ok`.\n\n"
        "Raw HTML stays text: <script>alert(1)</script> <img src=x onerror=alert(2)>\n\n"
        "![Annotation](media/snapshot.png)\n\n"
        "![External pixel](https://evil.example/track.png)\n\n"
        "![Vector](media/diagram.svg)\n\n"
        "[Safe link](https://example.com/details) and [Bad link](javascript:alert(3))\n\n"
        "> Quoted observation\n\n"
        "| Check | Value |\n| :--- | ---: |\n| Drift | 0.12 m |\n\n"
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
        title="reviewer + ChatGPT result",
        description="Human evaluation.",
        producer=EVALUATOR_ID,
        dest=f"{prefix}/result.json",
    )
    writer.add_file(
        review_md,
        ROLE_EVALUATOR_OUTPUT,
        title="review.md",
        description="File submitted with the approved human evaluation.",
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
        title="reviewer + ChatGPT",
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
        assert md["headings"] == [{"tag": "H5", "cls": "md-h1", "text": "Review Notes"}]
        assert md["injectedScripts"] == 0
        assert md["rawHtmlImgs"] == 0
        assert "<script>alert(1)</script>" in md["textContent"]
        assert md["errors"] == []
        assert len(md["images"]) == 1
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
        assert md["blockquotes"] == ["Quoted observation"]
        # Snapshot image is already rendered inline; extra.webp and diagram.svg remain in Outputs.
        output_srcs = [fig["imgSrc"] for fig in panel["outputFigures"]]
        assert not any(src.endswith("snapshot.png") for src in output_srcs)
        assert any(src.endswith("extra.webp") for src in output_srcs)
        for fig in panel["outputFigures"]:
            assert fig["originalHref"] == fig["imgSrc"]
        oversized = panel["mdSections"][1]
        assert oversized["title"] == "oversized.md"
        assert oversized["originalHref"].endswith("bundle/text/oversized.md")
        assert len(oversized["notes"]) == 1

    printed = result["static"][0]
    assert printed["scripts"] == 0
    assert printed["frames"] == 0
    printed_md = printed["panels"][0]["mdSections"][0]
    assert printed_md["injectedScripts"] == 0
    assert printed_md["headings"] == [{"tag": "H5", "cls": "md-h1", "text": "Review Notes"}]
    assert printed_md["images"][0]["src"].startswith("../../runs/")
    assert printed_md["originalHref"].startswith("../../runs/")
    assert printed_md["omitted"] == ["[Image omitted: External pixel]", "[Image omitted: Vector]"]
