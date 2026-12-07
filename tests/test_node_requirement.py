# SPDX-License-Identifier: Apache-2.0
"""Missing node skips the viewer tests locally but fails them in CI."""

import pytest

from conftest import require_node


def _no_node(_name):
    return None


def test_missing_node_fails_in_ci():
    # Catch any outcome, so a skip shows up here as a failure rather than skipping this test.
    with pytest.raises(BaseException) as outcome:
        require_node({"CI": "true"}, _no_node)
    assert outcome.type is pytest.fail.Exception
    assert "CI must not skip" in str(outcome.value)


def test_missing_node_skips_outside_ci():
    with pytest.raises(BaseException) as outcome:
        require_node({}, _no_node)
    assert outcome.type is pytest.skip.Exception


def test_present_node_is_returned():
    assert require_node({"CI": "true"}, lambda _name: "/usr/bin/node") == "/usr/bin/node"
