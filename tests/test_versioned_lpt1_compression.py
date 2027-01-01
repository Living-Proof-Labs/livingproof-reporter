# SPDX-License-Identifier: Apache-2.0
"""Lossless LPT1+gzip slimming of float-heavy evidence with exact decoded-byte identity."""

from __future__ import annotations

import gzip
import json
import math
import re
import subprocess
from hashlib import sha256
from pathlib import Path

from click.testing import CliRunner
from livingproof_results import copy_golden, rebuild_index, run_ids

from livingproof_reporter.assemble import assemble
from livingproof_reporter.cli import report
from livingproof_reporter.report_storage import decode_evidence, encode_evidence


def _make_health_snapshots(count: int = 320) -> bytes:
    snapshots = []
    for step in range(count):
        t = step * 0.02
        joints = {
            f"joint_{j}": {
                "position": math.sin(t * 1.7 + j * 0.31) * 0.85,
                "velocity": math.cos(t * 2.3 + j * 0.19) * 0.00007
                if j % 4 == 0
                else math.cos(t * 2.3 + j * 0.19) * 1.37,
            }
            for j in range(18)
        }
        snapshots.append(
            {
                "availability": {
                    "actuator_targets": "missing",
                    "base_pose": "present",
                    "contacts": "present",
                    "joints": "present",
                    "sensors": "present",
                },
                "items": {
                    "actuator_targets": None,
                    "base_pose": {
                        "frame_id": "world",
                        "orientation": {"w": 1.0, "x": 0.0, "y": -0.000051234567, "z": 0.0},
                        "position": {"x": -3.5 + t * 0.41, "y": math.sin(t) * 1e-5, "z": 0.665},
                        "unit": "m",
                    },
                    "contacts": [
                        {
                            "depth": 0.00185 + step * 1.3e-7 + c * 2.1e-6,
                            "geom_a": "",
                            "geom_b": "floor",
                        }
                        for c in range(4)
                    ],
                    "health/lpl_t1": {
                        "contacts": {
                            "age_ns": "0",
                            "description": "Booster T1 world contacts and falls against any world surface",
                            "id": "contacts",
                            "real_robot_only": False,
                            "status": "nominal",
                            "unit": "count",
                            "value": {
                                "base_height_m": 0.665 + math.sin(t) * 0.013,
                                "contact_count": 4,
                            },
                        }
                    },
                    "joints": joints,
                    "sensors": {
                        "gyro": [math.sin(t) * 0.11, math.cos(t) * 0.09, -1.0],
                        "orientation": [1.0, 0.0, 0.0, 0.0],
                        "range_front": [-1.0, 1.0606601717798212],
                    },
                },
                "time_ns": str(step * 20_000_000),
            }
        )
    return (
        json.dumps(
            {"format": "livingproof-health/1", "snapshots": snapshots},
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")


def _run_report_storage_js_fetch(viewer: Path, relative_path: str) -> bytes:
    """Execute the actual report_storage.js injected into index.html using Node's DecompressionStream."""
    html_text = (viewer / "index.html").read_text(encoding="utf-8")
    config_match = re.search(
        r'<script type="application/json" id="versioned-report-storage">(.*?)</script>',
        html_text,
        re.DOTALL,
    )
    script_match = re.search(
        r'<script data-root="([^"]+)">\n(.*?)\n</script>',
        html_text,
        re.DOTALL,
    )
    assert config_match is not None and script_match is not None
    harness = r"""
const fs = require("fs");
const path = require("path");
const viewerDir = process.argv[1];
const targetRel = process.argv[2];
const configText = process.argv[3];
const dataRoot = process.argv[4];
const scriptBody = process.argv[5];

const baseHref = "https://example.test/site/";
const configEl = { textContent: configText };
global.window = {
  location: { href: baseHref + "index.html" },
  fetch: async (input) => {
    const urlStr = input instanceof Request ? input.url : String(input);
    const u = new URL(urlStr);
    const rel = u.pathname.replace(/^\/site\//, "").split("/").map(decodeURIComponent).join("/");
    const fileBytes = fs.readFileSync(path.join(viewerDir, rel));
    return new Response(fileBytes, { status: 200 });
  },
};
global.document = {
  currentScript: { getAttribute: (name) => (name === "data-root" ? dataRoot : null) },
  getElementById: (id) => (id === "versioned-report-storage" ? configEl : null),
  readyState: "complete",
  documentElement: { nodeType: 1, hasAttribute: () => false, querySelectorAll: () => [] },
  addEventListener: () => {},
};
global.MutationObserver = class { observe() {} };

eval(scriptBody);

(async () => {
  const resp = await global.window.fetch(baseHref + targetRel);
  const buf = Buffer.from(await resp.arrayBuffer());
  process.stdout.write(buf);
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    proc = subprocess.run(
        [
            "node",
            "-e",
            harness,
            str(viewer),
            relative_path,
            config_match.group(1),
            script_match.group(1),
            script_match.group(2),
        ],
        capture_output=True,
        check=True,
    )
    return proc.stdout


def test_health_snapshots_lpt1_compresses_smaller_than_gzip_and_decodes_byte_identically(tmp_path):
    source = Path(copy_golden(tmp_path / "source"))
    run_id = run_ids(source)[0]
    run = source / "runs" / run_id
    manifest = json.loads((run / "run.json").read_text(encoding="utf-8"))

    original = _make_health_snapshots(count=500)
    assert len(original) > 1_000_000
    baseline_gz6 = gzip.compress(original, compresslevel=6, mtime=0)

    rel_in_run = "evaluators/livingproof-health/output/health-snapshots.json"
    snap_path = run / rel_in_run
    snap_path.parent.mkdir(parents=True, exist_ok=True)
    snap_path.write_bytes(original)
    manifest["artifacts"].append(
        {
            "path": rel_in_run,
            "sha256": sha256(original).hexdigest(),
            "media_type": "application/json",
            "size_bytes": len(original),
            "title": "Health snapshots",
            "description": "Recorded health snapshots.",
            "role": "file",
            "producer": "verifier",
        }
    )
    (run / "run.json").write_text(json.dumps(manifest), encoding="utf-8")
    rebuild_index(source)

    site = tmp_path / "site"
    rolling = site / "docs" / "reports"
    assemble(source, rolling)

    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--version",
            "1.0.0",
            "--viewer-dir",
            str(rolling),
            "--output",
            str(site / "reports"),
            "--compress",
            "--compress-rolling",
            str(rolling),
        ],
    )
    assert result.exit_code == 0, result.output + repr(result.exception)

    key = f"runs/{run_id}/{rel_in_run}"
    for viewer in (site / "reports" / "1.0.0", rolling):
        evidence = json.loads((viewer / "evidence-manifest.json").read_text(encoding="utf-8"))
        entry = evidence["files"][key]
        assert entry["encoding"] == "lpt1+gzip"
        assert entry["stored_size_bytes"] < len(baseline_gz6)
        assert entry["size_bytes"] == len(original)
        assert entry["sha256"] == sha256(original).hexdigest()
        assert not (viewer / key).exists()

        stored = (viewer / entry["stored"]).read_bytes()
        assert sha256(stored).hexdigest() == entry["stored_sha256"]
        # Exact decoded-byte identity in Python:
        py_decoded = decode_evidence(stored, entry["encoding"])
        assert py_decoded == original
        assert sha256(py_decoded).hexdigest() == entry["sha256"]
        # Exact decoded-byte identity via real report_storage.js in Node:
        js_decoded = _run_report_storage_js_fetch(viewer, key)
        assert js_decoded == original
        assert sha256(js_decoded).hexdigest() == entry["sha256"]


def test_lpt1_edge_case_floats_roundtrip_identically_in_python_and_js(tmp_path):
    edge_values = [
        0.0,
        -0.0,
        1.0,
        -1.0,
        0.1 + 0.2,
        1e-4,
        -1e-4,
        9.999999999999999e-05,
        6.990449688726828e-05,
        1e-5,
        -3.5e-12,
        5e-324,
        1e15 + 0.25,
        1e16,
        1e20,
        -9.876543210987654e-100,
    ]
    # Add enough varied floats so LPT1 beats plain gzip
    series = [math.sin(i * 0.137) * (10.0 ** ((i % 9) - 6)) for i in range(400)]
    payload = (
        json.dumps(
            {
                "edges": edge_values,
                "series": series,
                "note": "literal 1.2345 and unicode café",
            },
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")

    stored, encoding = encode_evidence(payload)
    assert encoding == "lpt1+gzip"
    assert decode_evidence(stored, encoding) == payload

    # Verify via report_storage.js decodeLpt1 + DecompressionStream in Node
    viewer = tmp_path / "viewer"
    viewer.mkdir()
    (viewer / "data.json.report-gz").write_bytes(stored)
    rs_js = (
        Path(__file__).resolve().parents[1] / "src" / "livingproof_reporter" / "report_storage.js"
    ).read_text(encoding="utf-8")
    (viewer / "index.html").write_text(
        '<!doctype html><html><head><meta charset="utf-8">\n'
        '<script type="application/json" id="versioned-report-storage">'
        '{"data.json":["data.json.report-gz",true]}'
        "</script>\n"
        '<script data-root="./">\n' + rs_js + "\n</script>\n</head><body></body></html>",
        encoding="utf-8",
    )
    js_decoded = _run_report_storage_js_fetch(viewer, "data.json")
    assert js_decoded == payload
