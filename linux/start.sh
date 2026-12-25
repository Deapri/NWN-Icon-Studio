#!/bin/sh
# Entry point for the Linux download. Keep setup local to this extracted copy.
set -eu
cd "$(dirname "$0")/app" || exit 1
if [ ! -x .venv/bin/python ] || ! cmp -s requirements.txt .venv/studio-requirements.txt; then
    if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
        echo "Install Python 3.11 or newer, then start Studio again." >&2
        exit 1
    fi
    echo "Setting up NWN Icon Studio in the extracted folder…"
    if ! python3 -m venv .venv; then
        echo "Check that this folder is writable and your Python includes venv and pip." >&2
        exit 1
    fi
    if ! .venv/bin/python -m pip install --require-virtualenv --disable-pip-version-check -r requirements.txt; then
        echo "Setup did not finish. Check the message above and start Studio again to retry." >&2
        exit 1
    fi
    cp requirements.txt .venv/studio-requirements.txt
fi
exec .venv/bin/python icon_studio.py "$@"
