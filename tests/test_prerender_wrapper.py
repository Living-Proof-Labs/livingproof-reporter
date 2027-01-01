# SPDX-License-Identifier: Apache-2.0
"""Check the actual printable wrapper's browser discovery without a real browser."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

WRAPPER = Path(__file__).resolve().parents[1] / "tools" / "printable" / "prerender.sh"


def _executable(path: Path, text: str = "#!/bin/bash\nexit 0\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


@pytest.fixture
def wrapper_environment(tmp_path):
    bin_dir = tmp_path / "bin"
    _executable(
        bin_dir / "node",
        '#!/bin/bash\nif [[ "$1" == "-e" ]]; then exit 0; fi\nprintf "%s\\n" "$@"\n',
    )
    (bin_dir / "dirname").symlink_to(shutil.which("dirname"))
    browsers = tmp_path / "browser cache"
    browsers.mkdir()
    env = dict(os.environ, PATH=str(bin_dir), PLAYWRIGHT_BROWSERS_PATH=str(browsers), CI="true")
    return bin_dir, browsers, env


def _run(env):
    return subprocess.run(
        [shutil.which("bash"), str(WRAPPER), "assembled report"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_native_chrome_takes_precedence(wrapper_environment):
    bin_dir, browsers, env = wrapper_environment
    native = _executable(bin_dir / "google-chrome")
    _executable(browsers / "chromium-123" / "chrome-linux64" / "chrome")
    result = _run(env)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-4:] == [
        "--chrome",
        str(native),
        "--report",
        "assembled report",
    ]


@pytest.mark.parametrize("platform", ["chrome-linux", "chrome-linux64", "chrome-linux-arm64"])
def test_shared_playwright_browser(wrapper_environment, platform):
    _, browsers, env = wrapper_environment
    invalid = browsers / "chromium-001" / platform / "chrome"
    invalid.parent.mkdir(parents=True)
    invalid.touch()
    chrome = _executable(browsers / "chromium-123" / platform / "chrome")
    result = _run(env)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-4:] == [
        "--chrome",
        str(chrome),
        "--report",
        "assembled report",
    ]


def test_missing_browser_still_fails_in_ci(wrapper_environment):
    _, browsers, env = wrapper_environment
    _executable(
        browsers / "chromium_headless_shell-123" / "chrome-linux64" / "chrome-headless-shell"
    )
    result = _run(env)
    assert result.returncode == 1
    assert "Chrome or Chromium and Node are required in CI" in result.stderr
    assert "--chrome" not in result.stdout


def test_missing_browser_skips_outside_ci(wrapper_environment):
    _, _, env = wrapper_environment
    result = _run(dict(env, CI="false"))
    assert result.returncode == 0
    assert "skipped" in result.stderr
    assert "--chrome" not in result.stdout


def test_missing_node_still_fails_in_ci(wrapper_environment):
    bin_dir, _, env = wrapper_environment
    _executable(bin_dir / "google-chrome")
    (bin_dir / "node").unlink()
    result = _run(env)
    assert result.returncode == 1
    assert "Chrome or Chromium and Node are required in CI" in result.stderr


def test_find_chrome_diagnostic_does_not_require_node(wrapper_environment):
    bin_dir, browsers, env = wrapper_environment
    chrome = _executable(browsers / "chromium-123" / "chrome-linux64" / "chrome")
    (bin_dir / "node").unlink()
    found = subprocess.run(
        [shutil.which("bash"), str(WRAPPER), "--find-chrome"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert found.returncode == 0, found.stderr
    assert found.stdout.strip() == str(chrome)
