"""Command line entry point: `puck <command>`."""

from __future__ import annotations

import argparse
from pathlib import Path

from meeting_puck import xvf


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


def main() -> None:
    parser = argparse.ArgumentParser(prog="puck", description="Meeting Puck")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ctl", help="read or write one XVF3800 control value")
    p.add_argument("command", help="e.g. VERSION, DOA_VALUE, LED_COLOR")
    p.add_argument("values", nargs="*", help="values to write (decimal or 0x hex)")
    p.set_defaults(func=cmd_ctl)

    p = sub.add_parser("spike", help="record to WAV while logging DoA, VAD and mute")
    p.add_argument("--seconds", type=float, default=30)
    p.add_argument("--out", type=Path, default=Path("recordings"))
    p.add_argument(
        "--mute-test",
        action="store_true",
        help="mute from the Mac between 10 s and 13 s to check the audio goes silent",
    )
    p.set_defaults(func=cmd_spike)

    args = parser.parse_args()
    try:
        args.func(args)
    except xvf.DeviceNotFound as e:
        raise SystemExit(str(e)) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
