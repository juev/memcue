#!/usr/bin/env bash
set -euo pipefail
umask 077
p=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cd "$p"
uv_bin=${UV_BIN:-$(command -v uv)}
python_bin=${HERMES_PYTHON:-$(command -v python3)}
sha=43849c6e9d4d773b83a8144b6373aedc67241a5d
mkdir -p "$p/home" "$p/xdg" "$p/tmp" "$p/profile/plugins/mem0"
run() { env -i HOME="$p/home" XDG_CACHE_HOME="$p/xdg" TMPDIR="$p/tmp" PATH=/usr/bin:/bin UV_NO_CONFIG=1 "$@"; }
if [[ ! -f upstream.tgz ]]; then
  run curl -qfsSL "https://codeload.github.com/mem0ai/mem0/tar.gz/$sha" -o "$p/upstream.tgz"
fi
printf '%s  %s\n' da2285987bf72e3d89bca3275659c11239a57c0265962f3393027a8c1026b588 upstream.tgz | sha256sum -c
run tar -xzf upstream.tgz --strip-components=3 -C "$p/profile/plugins/mem0" "mem0-$sha/integrations/hermes-plugin-mem0"
run "$uv_bin" venv --python "$python_bin" --no-python-downloads "$p/.venv"
run "$uv_bin" pip sync --python "$p/.venv/bin/python" --only-binary :all: "$p/requirements.txt"
run "$uv_bin" pip check --python "$p/.venv/bin/python"
