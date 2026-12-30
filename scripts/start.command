#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
test -x .venv/bin/python || python3.12 -m venv .venv
.venv/bin/python -m pip install -c constraints.txt .
exec .venv/bin/pp "$@"
