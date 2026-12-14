# SPDX-License-Identifier: Apache-2.0
"""The static viewer finds runs and files through index.json and run.json, never fixed paths."""

import json
import re
import subprocess
import threading
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import pytest
from livingproof_results import RunWriter, load_schema, save_run

from livingproof_reporter.server import create_server

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "local"
RUN_ID = "01a24dff-cd13-73cb-8d89-83c148deaabc"

# Skips without node locally, but fails in CI (see conftest.require_node).
pytestmark = pytest.mark.usefixtures("node")


def _probe(store: Path, query: dict | None = None, mutate=None) -> list[dict]:
    index = json.loads((store / "index.json").read_text(encoding="utf-8"))
    runs = {
        entry["manifest"]: json.loads((store / entry["manifest"]).read_text(encoding="utf-8"))
        for entry in index["runs"]
    }
    if mutate:
        mutate(runs)
    payload = {"index": index, "runs": runs, "schema": load_schema(), "query": query}
    done = subprocess.run(
        ["node", str(ROOT / "tests" / "viewer_probe.js")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.fixture
def served():
    servers = []

    def start(store: Path) -> str:
        server = create_server(store, host="127.0.0.1", port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _get(base: str, url: str) -> bytes:
    return urlopen(f"{base}/{url}").read()


def test_golden_run_is_listed_from_index_and_result_opened_through_artifacts(served):
    (record,) = _probe(FIXTURE)
    assert (record["id"], record["trial"]) == (RUN_ID, "local-fixture-trial")
    assert record["manifest"] == f"runs/{RUN_ID}/run.json"
    assert record["formatProblem"] is None
    assert record["entryProblem"] is None
    (result,) = record["results"]
    assert result["evaluator"] == "fixture-evaluator"

    base = served(FIXTURE)
    assert json.loads(_get(base, result["url"]))["conclusion"] == "PASS"
    assert (
        _get(base, result["url"])
        == (
            FIXTURE / "runs" / RUN_ID / "evaluators" / "fixture-evaluator" / "result.json"
        ).read_bytes()
    )
    assert record["byQuery"] == [result["url"]]


def test_result_is_found_wherever_run_json_says_it_is(tmp_path, served):
    sources = tmp_path / "src"
    sources.mkdir()
    (sources / "r.json").write_text('{"conclusion": "FAIL"}\n', encoding="utf-8")
    writer = RunWriter(tmp_path / "run")
    moved = writer.add_file(
        sources / "r.json",
        "evaluator-result",
        title="Odd one result",
        description="A result stored away from the default layout.",
        producer="odd one",
        dest="somewhere/else/my result.json",
    )
    assert moved.path == "somewhere/else/my result.json"
    writer.add_evaluator("odd one", title="Odd one", version="1", verdict="FAIL")
    writer.finish(trial="t", verdict="FAIL")
    store = tmp_path / "store"
    save_run(store, tmp_path / "run")

    (record,) = _probe(store, query={"producer": "odd one"})
    (result,) = record["results"]
    assert result["url"].endswith("/somewhere/else/my%20result.json")
    assert result["url"] == f"runs/{writer.id}/somewhere/else/{quote('my result.json')}"
    assert json.loads(_get(served(store), result["url"])) == {"conclusion": "FAIL"}
    assert record["byQuery"] == [result["url"]]


def test_viewer_refuses_unsafe_artifact_paths():
    def poison(runs):
        for run in runs.values():
            for artifact in run["artifacts"]:
                artifact["path"] = "../../outside.json"

    with pytest.raises(AssertionError, match="stay inside the run folder"):
        _probe(FIXTURE, mutate=poison)


def test_viewer_refuses_a_run_in_another_format():
    def other_format(runs):
        for run in runs.values():
            run["format"] = "livingproof-run-result/1.0.0"

    (record,) = _probe(FIXTURE, mutate=other_format)
    assert "Unsupported run format" in record["formatProblem"]


def test_nothing_in_source_or_fixtures_references_flat_run_files():
    flat = re.compile(r"runs/(?:<id>|\{id\}|[0-9a-f-]{36})\.json")
    offenders = [
        str(path.relative_to(ROOT))
        for base in (ROOT / "src", ROOT / "fixtures")
        for path in base.rglob("*")
        if path.is_file() and flat.search(path.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert offenders == []
    index = json.loads((FIXTURE / "index.json").read_text(encoding="utf-8"))
    assert all("path" not in entry and "manifest" in entry for entry in index["runs"])


def test_viewer_explains_that_flat_runs_are_no_longer_read():
    flat_index = {
        "runs": [{"id": RUN_ID, "verdict": "PASS", "trial": "t", "path": f"runs/{RUN_ID}.json"}]
    }
    done = subprocess.run(
        ["node", str(ROOT / "tests" / "viewer_probe.js")],
        input=json.dumps({"index": flat_index, "runs": {}, "schema": load_schema()}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    (record,) = json.loads(done.stdout)
    assert "flat run file" in record["entryProblem"]
    assert "no longer supported" in record["entryProblem"]
    assert record["results"] == []
