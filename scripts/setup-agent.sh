#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

command -v npm >/dev/null 2>&1 || { echo "Node.js/npm is required for the embedded DataAgent." >&2; exit 1; }

find_python() {
  local candidate resolved
  for candidate in "${PYTHON_BIN:-}" python3.14 python3.13 python3 python; do
    [ -n "$candidate" ] || continue
    resolved="$(command -v "$candidate" 2>/dev/null || true)"
    [ -n "$resolved" ] || continue
    if "$resolved" -c 'import sys; raise SystemExit(0 if (3,13) <= sys.version_info[:2] < (3,15) else 1)' >/dev/null 2>&1; then
      printf '%s\n' "$resolved"
      return 0
    fi
  done
  return 1
}

if [ ! -x .venv/bin/python ]; then
  PYTHON="$(find_python || true)"
  if [ -z "$PYTHON" ]; then
    echo "DataControl requires Python 3.13 or 3.14, but no compatible interpreter was found." >&2
    echo "Set PYTHON_BIN to a Python 3.13/3.14 interpreter, or install Python 3.13+." >&2
    exit 1
  fi
  echo "Creating shared DataControl environment with $PYTHON ($("$PYTHON" --version 2>&1))"
  "$PYTHON" -m venv .venv
  .venv/bin/python -m pip install -U pip
  .venv/bin/python -m pip install -e '.[dev]'
fi

PYTHON="$ROOT/.venv/bin/python"
"$PYTHON" -c 'import sys; raise SystemExit(0 if (3,13) <= sys.version_info[:2] < (3,15) else 1)' >/dev/null 2>&1 || {
  echo "Existing .venv uses $($PYTHON --version 2>&1). Recreate .venv with Python 3.13 or 3.14." >&2
  exit 1
}

echo "Embedded DataAgent Python: $PYTHON ($($PYTHON --version 2>&1))"

# Do not downgrade to a vulnerable wheel for Intel macOS.
echo "Installing patched cryptography runtime..."
if [ "$(uname -s)" = "Darwin" ] && [ "$(uname -m)" = "x86_64" ]; then
  command -v cargo >/dev/null || { echo "Intel macOS requires an approved Rust/OpenSSL toolchain or a prebuilt cryptography 50+ wheel." >&2; exit 1; }
  "$PYTHON" -m pip install 'cryptography>=50.0.0,<51'
else
  "$PYTHON" -m pip install --only-binary=:all: 'cryptography>=50.0.0,<51'
fi
"$PYTHON" -m pip install -e './agent[all]'

(cd agent/dsh && npm install --no-audit --no-fund)
# Installing or repairing a development runtime must not run its test suite.
# CI retains the full guard-plugin tests; local setup only needs the built guard.
(cd agent/guard-plugin && npm install --no-audit --no-fund && npm run build)
DSH_HOME="$ROOT/.local/dsh-home-v0.2.2-rc.5" bash agent/scripts/setup_dataagent.sh

"$PYTHON" -c 'import agent3, dataagent_gateway, cryptography; print("Agent Python imports OK; cryptography=" + cryptography.__version__)'
[ -x agent/dsh/node_modules/.bin/dsh ] || { echo "dsh installation did not produce agent/dsh/node_modules/.bin/dsh" >&2; exit 1; }
for profile in dataagent dataagent-headless dataagent-headless-multi; do
  [ -f ".local/dsh-home-v0.2.2-rc.5/profiles/$profile/package.json" ] || {
    echo "DataAgent profile $profile bootstrap did not complete." >&2
    exit 1
  }
done

# The third-party provider is preinstalled for developer convenience, but
# failure never prevents the official model or the metadata portal from starting.
# All public-provider requests still require choosing "免费模型测试" in the UI.
if [ "${DATACONTROL_ALLOW_EXTERNAL_TEST:-0}" = "1" ] && ! bash "$ROOT/scripts/setup-free-model-test.sh"; then
  echo "[DataControl] Optional free model install unavailable; official DeepSeek remains usable." >&2
fi

echo "Embedded DataAgent setup complete (shared .venv + local dsh profile)."
