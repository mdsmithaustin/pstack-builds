#!/usr/bin/env bash
set -euo pipefail

if [[ -n ${XDG_CACHE_HOME:-} ]]; then
  exec "$@"
fi

# Playwright installed its browser before the test cache was created.
if [[ $(uname -s) == Linux && -z ${PLAYWRIGHT_BROWSERS_PATH:-} ]]; then
  export PLAYWRIGHT_BROWSERS_PATH="$HOME/.cache/ms-playwright"
fi

cache=$(mktemp -d "${TMPDIR:-/tmp}/workshop-test.XXXXXXXX")
trap 'rm -r -- "$cache"' EXIT
export XDG_CACHE_HOME="$cache"
"$@"
