#!/usr/bin/env zsh
set -euo pipefail
if [[ ! -f "pyproject.toml" ]]; then
  echo "ERROR: Wrong working directory ($(pwd)). Expected repo root containing pyproject.toml." >&2
  exit 1
fi
