#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

python_bin="${RAIA_PYTHON:-python}"
if ! "$python_bin" -c 'import sys, tkinter; sys.exit(not (sys.platform == "win32" and sys.maxsize > 2**32 and sys.version_info[:2] == (3, 11)))'; then
    printf '%s\n' 'Abra no Git Bash com Python 3.11 x64 e Tcl/Tk instalados. RAIA_PYTHON pode indicar o executável.' >&2
    exit 1
fi

if [[ ! -f .venv/Scripts/python.exe ]]; then
    "$python_bin" -m venv .venv
fi
.venv/Scripts/python.exe -m pip install --only-binary=:all: -r boxe/requirements.txt
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe preparar.py "$@"
printf '\nPara abrir o painel: .venv/Scripts/python.exe demonstrar.py\n'
