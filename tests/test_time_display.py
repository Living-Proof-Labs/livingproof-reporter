# SPDX-License-Identifier: Apache-2.0
"""Stored timestamps are drawn in the earlier report's readable form."""

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "time_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"

pytestmark = pytest.mark.usefixtures("node")

PARSEABLE = (
    "2026-12-10T08:57:32Z",
    "2026-12-10T08:57:33Z",
    "2026-12-09T23:41:33Z",
    "2026-12-06T19:26:34Z",
    "2026-12-10T00:00:00Z",
    "2026-12-10T08:57:33.120Z",
    "2026-12-10T08:57:33+00:00",
)
UNPARSEABLE = (
    "not-a-time",
    "2026-12-10T08:57:33Z <img>",
    "2026-13-40T99:99:99Z",
    "2026-12-10 · note",
)
READABLE = re.compile(r"\d{1,2} [A-Z][a-z]{2,8} \d{4}, \d{2}:\d{2} .+")


def _report() -> dict:
    graded = (
        "Published by Living Proof Labs · Tier Test-system status · Graded 2026-12-10T08:57:33Z"
    )
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(
            {
                "values": [*PARSEABLE, *UNPARSEABLE, None, "", 1765357053],
                "origins": [
                    graded,
                    "Graded 2026-12-10T08:57:33Z",
                    "Graded not-a-time",
                    "Published by A · Graded 2026-12-10 · note",
                    "Published by Living Proof Labs · Tier Verdict",
                ],
            }
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _visible(pieces: list[dict]) -> str:
    text = ""
    for piece in pieces:
        if piece["kind"] == "text":
            text += piece["text"]
        else:
            text += piece["prefix"] + piece["text"]
    return text


def test_a_stored_instant_matches_the_earlier_report_script():
    report = _report()
    by_input = {item["input"]: item for item in report["values"] if isinstance(item["input"], str)}
    assert report["zoneName"]
    for raw in PARSEABLE:
        item = by_input[raw]
        assert item["missing"] is False
        assert item["datetime"] == raw
        assert item["text"] == item["reference"]
        assert item["reference"]
        assert READABLE.fullmatch(item["text"])
        assert item["text"].endswith(" " + report["zoneName"])
    # The zone name is the runtime's local zone. At offset zero the clock
    # time is the stored UTC hour and minute, with no invented shift.
    if report["offsetMinutes"] == 0:
        utc = "10 Dec 2026, 08:57 " + report["zoneName"]
        assert by_input["2026-12-10T08:57:33Z"]["text"] == utc
        assert by_input["2026-12-10T00:00:00Z"]["text"].startswith("10 Dec 2026, 00:00 ")
        assert by_input["2026-12-06T19:26:34Z"]["text"].startswith("6 Dec 2026, 19:26 ")


def test_an_unparseable_value_is_shown_unchanged():
    report = _report()
    by_input = {item["input"]: item for item in report["values"]}
    for raw in UNPARSEABLE:
        item = by_input[raw]
        assert item["missing"] is False
        assert item["text"] == raw
        assert item["datetime"] is None
        assert item["reference"] == ""


def test_a_missing_value_is_not_given_a_time():
    report = _report()
    missing = [item for item in report["values"] if item["input"] in (None, "")]
    assert [item["input"] for item in missing] == [None, ""]
    for item in missing:
        assert item["missing"] is True
        assert item["text"] is None
        assert item["datetime"] is None
    number = next(item for item in report["values"] if item["input"] == 1765357053)
    assert number["missing"] is True
    assert number["text"] is None


def test_the_graded_line_formats_only_its_stored_completed_at():
    report = _report()
    origins = {item["input"]: item["pieces"] for item in report["origins"]}
    graded = (
        "Published by Living Proof Labs · Tier Test-system status · Graded 2026-12-10T08:57:33Z"
    )
    pieces = origins[graded]
    times = [piece for piece in pieces if piece["kind"] == "time"]
    expected = next(
        item["text"] for item in report["values"] if item["input"] == "2026-12-10T08:57:33Z"
    )
    assert len(times) == 1
    assert times[0]["prefix"] == "Graded "
    assert times[0]["datetime"] == "2026-12-10T08:57:33Z"
    assert times[0]["text"] == expected
    if report["offsetMinutes"] == 0:
        assert expected == "10 Dec 2026, 08:57 " + report["zoneName"]
    assert _visible(pieces).startswith(
        "Published by Living Proof Labs · Tier Test-system status · Graded "
    )
    assert "2026-12-10T08:00:00Z" not in _visible(pieces)

    alone = origins["Graded 2026-12-10T08:57:33Z"]
    assert alone[0]["kind"] == "time"
    assert alone[0]["datetime"] == "2026-12-10T08:57:33Z"

    raw = origins["Graded not-a-time"]
    assert raw == [{"kind": "text", "text": "Graded not-a-time"}]
    embedded = origins["Published by A · Graded 2026-12-10 · note"]
    assert [piece["kind"] for piece in embedded] == ["text", "text"]
    assert _visible(embedded) == "Published by A · Graded 2026-12-10 · note"

    untitled = origins["Published by Living Proof Labs · Tier Verdict"]
    assert untitled == [{"kind": "text", "text": "Published by Living Proof Labs · Tier Verdict"}]


def test_the_page_keeps_the_stored_value_on_the_time_element():
    source = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    built = (STATIC / "app.js").read_text(encoding="utf-8")
    helper = (ROOT / "viewer" / "src" / "time.ts").read_text(encoding="utf-8")
    assert '"Started At"' in source
    assert '"Completed At"' in source
    assert 'createElement("time")' in source
    assert "dateTime = datetime" in source
    assert "title = datetime" in source
    assert "storedTimeText" in source
    assert "originPieces" in source
    assert "openingMeta(run && run.started_at" in source
    assert "textContent = stored" in source
    assert "Started At" in built
    assert "Completed At" in built
    for text in (source, built):
        assert "innerHTML" not in text
    labels = source[source.index("TIME_LABELS") : source.index("function appendStoredTime")]
    assert '"Started At"' in labels
    assert '"Completed At"' in labels
    assert '"Trial"' not in labels
    assert "hourCycle" in helper
    assert '"h23"' in helper
    assert '"en-GB"' in helper
    assert "timeZoneName" in helper
    assert "innerHTML" not in helper
