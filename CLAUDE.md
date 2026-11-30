# Meeting Puck

Table-top meeting recorder: ReSpeaker XVF3800 puck over USB, Python app on the Mac, fully offline transcription to Markdown. Start with README.md.

## Rules

- **Every `./puck.py` command, option, key binding and environment variable is documented in README.md ("Commands and options").** When you add, change or remove one, update that section and the argparse `help=` text in the same change. No hidden options.
- Never use em dashes anywhere (code, comments, docs, commit messages).
- Ask before committing or pushing, and before any `brew install`.
- Never commit meeting content: transcripts, WAVs, `recordings/`, `names.txt`. Check `git status --short` before every commit.
- Everything installs inside the project (uv `.venv/`, `models/`, `vendor/`). Prefer wheels that bundle native libraries over host installs.
- Label theories as theories, separate from confirmed facts. Try the obvious and documented fixes first.

## Dev

```sh
./puck.py --help
uv run ruff format . && uv run ruff check . && uv run pytest
```

Python 3.15, uv, ruff. Code in `src/meeting_puck/`, tests in `tests/` (no device needed).
