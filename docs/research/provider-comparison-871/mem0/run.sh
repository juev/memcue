#!/usr/bin/env bash
set -euo pipefail
umask 077
p=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
mode=${1:-fixture}
[[ $# -le 2 && ( "$mode" == fixture || "$mode" == local ) ]]
if [[ $# -eq 0 ]]; then set -- "$mode"; fi
h=$(mktemp -d "$p/$mode.XXXXXXXX")
mkdir -p "$h/home" "$h/profile/plugins" "$h/xdg" "$h/tmp"
ln -s "$p/profile/plugins/mem0" "$h/profile/plugins/mem0"
cd "$h"
env -i HOME="$h/home" HERMES_HOME="$h/profile" XDG_CACHE_HOME="$h/xdg" XDG_STATE_HOME="$h/xdg" TMPDIR="$h/tmp" MEM0_DIR="$h/home/.mem0" MEM0_TELEMETRY=false MEM0_TEST_EXPLICIT="${MEM0_TEST_EXPLICIT:-0}" OLLAMA_TEST_TIMEOUT="${OLLAMA_TEST_TIMEOUT:-90}" PATH=/usr/bin:/bin PYTHONPATH="${HERMES_SRC:?set the tested Hermes source root}" PYTHONDONTWRITEBYTECODE=1 "$p/.venv/bin/python" "$p/smoke.py" "$@"
