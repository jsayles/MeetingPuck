# Meeting Puck

Table-top meeting recorder: ReSpeaker XVF3800 puck over USB, Python app on the Mac, fully offline transcription to Markdown. Start with README.md.

## THE CHIP DOES IT FIRST (read before touching anything the XVF3800 does)

**The XVF3800 is the product. Let the chip do everything it already does: beamforming, direction of arrival, the LED direction ring, mute, the button. The app only sets the chip's own settings and picks between its built-in modes.**

- **THINK TWICE, THEN ASK, before moving any chip function into software.** Re-doing in Python what the firmware already does (computing a direction, drawing the ring LED by LED, replacing a firmware mode) needs the user's explicit go-ahead, stated as such, with the trade-off spelled out: "this takes X away from the chip".
- **A question is not a change request.** "Can we...?", "What would it take...?", "Is it possible...?" are questions about capabilities. Answer them. Do not implement until the user says to.
- If a chip mode almost does what is wanted, prefer switching between chip modes or setting chip parameters over replacing the mode.
- Lesson learned (2026-11-30): to keep the ring lit in silence, the app took over drawing the direction light from `DOA_VALUE`. It pointed the wrong way where the firmware's own DoA ring had worked. The fix was to give the pointing back to the chip and only switch modes around it.

## Rules

- **`./puck.py` has no subcommands:** `./puck.py [TITLE WORDS...] [options]` starts a session; everything else is an option.
- **Every option has a `--long-form` and a short form made of its initials** (`--keep-audio` / `-ka`). A one-word option may use more of the word when its initial is taken (`--speakers` / `-sp`, since `-s` is `--setup`).
- **A setting you can give at launch and change mid-session uses the same name in both:** the `:` command accepts the option's short and long names (`-sp` / `--speakers` and `:sp` / `:speakers`).
- **Any new or changed option, key or `:` command must update, in the same change:**
  1. the `-h` text: an option's argparse `help=` (say the default), or the `KEYS` / `COMMAND_HELP` table in `src/meeting_puck/commands.py` for keys and `:` commands (that table builds both `-h` and the in-session `:h`);
  2. README.md ("Options" and "Keys and `:` commands"), plus environment variables there.
  No hidden options. `tests/test_cli.py` fails if anything is missing from `-h` or the README.
- Never use em dashes anywhere (code, comments, docs, commit messages).
- Ask before committing or pushing, and before any `brew install`.
- Never commit meeting content: transcripts, WAVs, `recordings/`, `names.txt`. Check `git status --short` before every commit.
- Everything installs inside the project (uv `.venv/`, `models/`, `vendor/`). Prefer wheels that bundle native libraries over host installs.
- Label theories as theories, separate from confirmed facts. Try the obvious and documented fixes first.
- **Every user-visible change gets a line under `## [Unreleased]` in CHANGELOG.md** (Added / Changed / Fixed / Removed), in the same commit.

## Releases

Semantic versioning; the version lives only in `pyproject.toml`. To release X.Y.Z (ask first):

1. Rename `[Unreleased]` to `[X.Y.Z] - YYYY-MM-DD`, add a fresh empty `[Unreleased]`, update the compare links at the bottom.
2. Set `version = "X.Y.Z"` in `pyproject.toml`, run `uv lock`, then the dev checks.
3. Commit `Release X.Y.Z`, tag `vX.Y.Z`, push with the tag.
4. `gh release create vX.Y.Z --title "X.Y.Z" --notes-file <that version's CHANGELOG section>`.

## Dev

```sh
./puck.py -h
uv run ruff format . && uv run ruff check . && uv run pytest
```

Python 3.15, uv, ruff. Code in `src/meeting_puck/`, tests in `tests/` (no device needed).
