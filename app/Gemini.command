#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/opt/node@24/bin:/usr/local/opt/node@24/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
unset OPENAI_API_KEY ANTHROPIC_API_KEY GEMINI_API_KEY GOOGLE_API_KEY ANTHROPIC_AUTH_TOKEN
exec .venv/bin/python -B -E -s -X utf8 gemini_agent.py --login
