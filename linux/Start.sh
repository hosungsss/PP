#!/usr/bin/env bash
set -eu
umask 077
cd "$(dirname "$(readlink -f "$0")")"
export PATH="$HOME/.local/bin:$PATH"
unset OPENAI_API_KEY ANTHROPIC_API_KEY GEMINI_API_KEY GOOGLE_API_KEY ANTHROPIC_AUTH_TOKEN
exec .venv/bin/python -B -E -s -X utf8 desktop.py "$@"
