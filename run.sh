#!/usr/bin/env sh
# macOS / Linux launcher. First run creates .venv and installs Textual.
#   ./run.sh            live view
#   ./run.sh --demo     tour on sample data
set -e
root="$(cd "$(dirname "$0")" && pwd)"
py="$root/.venv/bin/python"
if [ ! -x "$py" ]; then
  echo "Setting up Python environment (first run)..."
  python3 -m venv "$root/.venv"
  "$py" -m pip install --disable-pip-version-check -q -r "$root/requirements.txt"
fi
export COLORTERM=truecolor PYTHONIOENCODING=utf-8
cd "$root" && exec "$py" -m cdcli "$@"
