#!/usr/bin/env python3
"""Meeting Puck, like Django's manage.py.

    ./puck.py                      start a session (muted: press space to begin)
    ./puck.py weekly meeting       titled transcript
    ./puck.py --help               every option, key and : command
    ~/Projects/jsayles/MeetingPuck/puck.py   # from any folder

Started with any Python 3, it re-runs itself through `uv run` in this project's
.venv (syncing dependencies first if needed). The current folder is kept, so
output lands where you run it. Stdlib only above the hand-off.
"""

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"

if Path(sys.prefix).resolve() != VENV.resolve():
    uv = shutil.which("uv")
    if uv is None:
        sys.exit("uv not found on PATH. Install it from https://docs.astral.sh/uv/")
    script = str(Path(__file__).resolve())
    os.execv(uv, [uv, "run", "--quiet", "--project", str(ROOT), "python", script, *sys.argv[1:]])

from meeting_puck.cli import main  # noqa: E402

main()
