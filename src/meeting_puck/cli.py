"""Command line: `./puck.py [TITLE WORDS...] [options]`.

Every option has a --long-form and a short form made of its initials
(--keep-audio / -ka). Every option, key and `:` command must show in `-h`:
options through their help= text, keys and `:` commands through the table in
commands.py. README.md documents the same list.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from meeting_puck import __version__, audio, config, xvf
from meeting_puck.commands import COMMAND_HELP, KEYS, table
from meeting_puck.models import ModelMissing

EXAMPLES = [
    ("./puck.py", "start a session (muted: press space to begin)"),
    ("./puck.py weekly meeting", "transcript recordings/YYYYMMDD_HHMM_weekly_meeting.md"),
    ("./puck.py -ka board review", "also keep the audio as a WAV"),
    ("./puck.py -f memo.m4a client call", "transcribe a recording made without the puck"),
    (
        "./puck.py --setup",
        "write puck.toml, download the models, make the puck dark when idle (once)",
    ),
]


def epilog() -> str:
    return "\n".join(
        [
            "examples:",
            *table(EXAMPLES),
            "",
            "keys while recording:",
            *table(KEYS),
            "",
            "commands (type : first, Enter runs, Esc cancels):",
            *table(COMMAND_HELP),
            "",
            "Full reference: README.md",
        ]
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="puck.py",
        description="Meeting Puck: record a meeting from the puck to a Markdown transcript, "
        "fully offline.",
        epilog=epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    p.add_argument(
        "title",
        nargs="*",
        help="optional meeting title, added to the file name (e.g. weekly meeting)",
    )
    p.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help="show the version and exit",
    )
    p.add_argument(
        "-s",
        "--setup",
        action="store_true",
        help="write puck.toml if missing (settings, picks thread count for this Mac), "
        "download the models its backend needs into models/, save a dark ring to the "
        "puck's flash so it is dark when not recording (skipped if no puck), and exit",
    )
    p.add_argument(
        "-o",
        "--out",
        type=Path,
        default=Path("recordings"),
        metavar="DIR",
        help="folder for the transcript (default: recordings)",
    )
    p.add_argument(
        "-f",
        "--file",
        type=Path,
        metavar="PATH",
        help="transcribe this audio file instead of recording from the puck (any format "
        "macOS reads: m4a, wav, mp3, aiff), then exit (default: record live)",
    )
    p.add_argument(
        "-ka",
        "--keep-audio",
        action="store_true",
        help="also save the audio as a WAV beside the transcript (default: off)",
    )
    p.add_argument(
        "-sp",
        "--speakers",
        type=int,
        metavar="N",
        help="expect N speakers: at most N, and room is kept for them after "
        "introductions end; change it mid-session with :sp (default: no count)",
    )
    p.add_argument(
        "-ms",
        "--max-seconds",
        type=float,
        metavar="S",
        help="stop by itself after S seconds, for testing (default: run until stopped)",
    )
    return p


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    title = " ".join(args.title).strip() or None

    if args.setup:
        recording_opts = args.keep_audio or args.speakers or args.max_seconds or args.file
        if title or recording_opts or args.out != Path("recordings"):
            parser.error("--setup only writes puck.toml and downloads models; use it on its own")
        _setup()
        return

    from meeting_puck import session

    if args.file is not None:
        if args.keep_audio or args.max_seconds:
            parser.error("--file reads a recording; --keep-audio and --max-seconds are for live")
        if not args.file.is_file():
            parser.error(f"--file: no such file: {args.file}")
        try:
            session.transcribe_file(
                cfg=config.load(),
                src=args.file,
                out_dir=args.out,
                title=title,
                max_speakers=args.speakers,
            )
        except (audio.ConvertError, ModelMissing, config.ConfigError) as e:
            raise SystemExit(str(e)) from None
        except KeyboardInterrupt:
            raise SystemExit(130) from None
        return

    try:
        session.run(
            cfg=config.load(),
            out_dir=args.out,
            keep_audio=args.keep_audio,
            title=title,
            max_speakers=args.speakers,
            max_seconds=args.max_seconds,
        )
    except (xvf.DeviceNotFound, ModelMissing, config.ConfigError) as e:
        raise SystemExit(str(e)) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None


def _setup() -> None:
    from meeting_puck import models

    if config.write_default():
        print(f"wrote    {config.CONFIG_PATH} (edit it to change settings)")
    else:
        print(f"using    {config.CONFIG_PATH}")
    try:
        cfg = config.load()
    except config.ConfigError as e:
        raise SystemExit(str(e)) from None
    print(f"backend  {cfg.backend}")
    models.setup(models.needed(cfg))
    _setup_puck()


def _setup_puck() -> None:
    from meeting_puck.leds import NotIdle, save_dark_default

    try:
        with xvf.XVF3800.open() as dev:
            save_dark_default(dev)
    except xvf.DeviceNotFound:
        print("puck     not found, skipped (plug it in and run --setup again to make it dark)")
    except NotIdle as e:
        raise SystemExit(f"puck     {e}") from None
    else:
        print("puck     saved a dark ring to its flash (dark whenever puck.py is not running)")


if __name__ == "__main__":
    main()
