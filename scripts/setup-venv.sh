#!/usr/bin/env bash
# Recreate venv with wheels matching this machine's native Python architecture.
set -euo pipefail
cd "$(dirname "$0")/.."

ARCH="$(uname -m)"
echo "Detected machine architecture: ${ARCH}"

if [[ -d .venv ]]; then
  echo "Removing existing .venv (may have wrong arch wheels)..."
  rm -rf .venv
fi

if [[ "${ARCH}" == "arm64" ]]; then
  # Prefer native Apple Silicon Python even if the shell is Rosetta (x86_64).
  PYTHON="arch -arm64 python3"
else
  PYTHON="python3"
fi

echo "Creating venv with: ${PYTHON}"
${PYTHON} -m venv .venv
source .venv/bin/activate
python -c "import platform; print('Python arch:', platform.machine())"

pip install --upgrade pip
pip install -r requirements-dev.txt -r account-service/requirements.txt -r gateway/requirements.txt

echo ""
echo "Setup complete. Run: source .venv/bin/activate && pytest -v"
