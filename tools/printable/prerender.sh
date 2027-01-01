#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# CI step: write print/<run-id>/index.html for each assembled report given.
#   tools/printable/prerender.sh <report-dir> [<report-dir> ...]
# Needs Node 20+ and Chrome or Chromium (native or Playwright's browser image).
# In CI (CI=true) a missing Chrome fails the build; elsewhere the step is
# skipped with a note, and the reports simply have no printable pages.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
chrome=""
for name in google-chrome google-chrome-stable chromium chromium-browser; do
  if command -v "$name" >/dev/null 2>&1; then chrome="$(command -v "$name")"; break; fi
done
# The shared browser-development image provides Playwright's full Chromium
# binary below its browser cache rather than a system command on PATH.
# Use full Chromium, not chrome-headless-shell: the prerender opens its own
# DevTools browser and profile.
if [ -z "$chrome" ]; then
  for candidate in "${PLAYWRIGHT_BROWSERS_PATH:-/ms-playwright}"/chromium-*/chrome-linux*/chrome; do
    if [ -f "$candidate" ] && [ -x "$candidate" ]; then chrome="$candidate"; break; fi
  done
fi
if [ "${1:-}" = "--find-chrome" ]; then
  [ -n "$chrome" ] || exit 1
  printf '%s\n' "$chrome"
  exit 0
fi
if [ -z "$chrome" ] || ! command -v node >/dev/null 2>&1; then
  if [ "${CI:-}" = "true" ]; then
    echo "printable pages: Chrome or Chromium and Node are required in CI" >&2
    exit 1
  fi
  echo "printable pages: skipped (Chrome or Node not found); reports have no printable pages" >&2
  exit 0
fi
# Node 20 has WebSocket behind a flag; Node 22+ has it on.
flags=()
if ! node -e 'process.exit(typeof WebSocket === "undefined" ? 1 : 0)'; then
  flags+=(--experimental-websocket)
fi
for report in "$@"; do
  printf 'printable pages: %s ' "$report"
  node "${flags[@]}" "$here/prerender.mjs" --chrome "$chrome" --report "$report"
done
