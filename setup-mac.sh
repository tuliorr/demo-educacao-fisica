#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

python_bin="${RAIA_PYTHON:-python3.11}"
if ! "$python_bin" -c 'import platform, sys, tkinter; sys.exit(not (sys.platform == "darwin" and platform.machine() in ("arm64", "x86_64") and sys.version_info[:2] == (3, 11)))'; then
    printf '%s\n' 'Use Python 3.11 para macOS com Tcl/Tk. RAIA_PYTHON pode indicar o executável.' >&2
    exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
    "$python_bin" -m venv .venv
fi
.venv/bin/python -m pip install --only-binary=:all: -r boxe/requirements.txt
.venv/bin/python -m pip check
.venv/bin/python preparar.py "$@"
printf '\nPara abrir o painel: .venv/bin/python demonstrar.py\n'
