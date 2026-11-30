"""Command line entry point: `puck <command>`."""

from __future__ import annotations

import argparse
from pathlib import Path

from meeting_puck import xvf
from meeting_puck.models import ModelMissing


def _parse_number(text: str) -> int | float:
    if text.lower().startswith("0x"):
        return int(text, 16)
    try:
        return int(text)
    except ValueError:
        return float(text)


def cmd_ctl(args: argparse.Namespace) -> None:
    name = args.command.upper()
    if name not in xvf.COMMANDS:
        known = ", ".join(sorted(xvf.COMMANDS))
        raise SystemExit(f"Unknown command {name}. Known: {known}")
    with xvf.XVF3800.open() as dev:
        if args.values:
            dev.write(name, *(_parse_number(v) for v in args.values))
            print(f"{name} <- {' '.join(args.values)}")
        else:
            print(f"{name}: {list(dev.read(name))}")


def cmd_spike(args: argparse.Namespace) -> None:
    from meeting_puck import spike

    spike.run(seconds=args.seconds, out_dir=args.out, mute_test=args.mute_test)


def cmd_setup(args: argparse.Namespace) -> None:
    from meeting_puck import models

    models.setup(models.ALL if not args.vad_only else (models.SILERO_VAD,))


def cmd_record(args: argparse.Namespace) -> None:
    from meeting_puck import session

    session.run(
        out_dir=args.out,
        keep_audio=args.keep_audio,
        max_speakers=args.speakers,
        max_seconds=args.seconds,
    )


def cmd_vadtest(args: argparse.Namespace) -> None:
    from meeting_puck import vadtest

    vadtest.run(out_dir=args.out, music=not args.no_music, scale=args.scale)


def main() -> None:
    parser = argparse.ArgumentParser(prog="puck.py", description="Meeting Puck")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ctl", help="read or write one XVF3800 control value")
    p.add_argument("command", help="e.g. VERSION, DOA_VALUE, LED_COLOR")
    p.add_argument("values", nargs="*", help="values to write (decimal or 0x hex)")
    p.set_defaults(func=cmd_ctl)

    p = sub.add_parser("spike", help="record to WAV while logging DoA, VAD and mute")
    p.add_argument("--seconds", type=float, default=30, help="how long to record (default 30)")
    p.add_argument(
        "--out", type=Path, default=Path("recordings"), help="output folder (default recordings)"
    )
    p.add_argument(
        "--mute-test",
        action="store_true",
        help="mute from the Mac between 10 s and 13 s to check the audio goes silent",
    )
    p.set_defaults(func=cmd_spike)

    p = sub.add_parser("setup", help="download the local models into models/ (once)")
    p.add_argument("--vad-only", action="store_true", help="only the small Silero VAD model")
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("record", help="record a meeting to a Markdown transcript")
    p.add_argument(
        "--out",
        type=Path,
        default=Path("recordings"),
        help="folder for the transcript (default recordings)",
    )
    p.add_argument("--keep-audio", action="store_true", help="also save a WAV beside it")
    p.add_argument(
        "--speakers",
        type=int,
        default=None,
        help="at most this many speakers (optional cap; default no cap)",
    )
    p.add_argument(
        "--seconds", type=float, default=None, help="stop by itself after this long (for testing)"
    )
    p.set_defaults(func=cmd_record)

    p = sub.add_parser("vadtest", help="guided test of the chip's speech detection")
    p.add_argument(
        "--out", type=Path, default=Path("recordings"), help="output folder (default recordings)"
    )
    p.add_argument("--no-music", action="store_true", help="skip the music phase")
    p.add_argument(
        "--scale",
        type=float,
        default=1.0,
        help="multiply every phase length, e.g. 0.15 for a quick check (default 1)",
    )
    p.set_defaults(func=cmd_vadtest)

    args = parser.parse_args()
    try:
        args.func(args)
    except (xvf.DeviceNotFound, ModelMissing) as e:
        raise SystemExit(str(e)) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
