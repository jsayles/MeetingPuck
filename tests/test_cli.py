"""The command line: flags, title words, and that -h lists everything."""

import re
from pathlib import Path

import pytest

from meeting_puck.cli import build_parser
from meeting_puck.commands import COMMAND_HELP, KEYS

README = Path(__file__).resolve().parents[1] / "README.md"


def parse(*argv):
    return build_parser().parse_args(list(argv))


def test_no_args_records_untitled():
    a = parse()
    assert a.title == [] and not a.setup and a.out == Path("recordings")


def test_title_words_and_short_flags():
    a = parse("weekly", "meeting", "-ka", "-sp", "3", "-o", "x", "-ms", "2")
    assert a.title == ["weekly", "meeting"]
    assert a.keep_audio and a.speakers == 3 and a.out == Path("x") and a.max_seconds == 2


def test_long_flags():
    a = parse("--keep-audio", "--speakers", "2", "--out", "y", "--max-seconds", "1", "--setup")
    assert a.keep_audio and a.speakers == 2 and a.out == Path("y") and a.max_seconds == 1
    assert a.setup


def test_no_abbreviations():
    with pytest.raises(SystemExit):
        parse("--keep")


def test_setup_must_be_alone(capsys):
    from meeting_puck.cli import main

    with pytest.raises(SystemExit):
        main(["--setup", "weekly"])
    assert "--setup only writes puck.toml and downloads models" in capsys.readouterr().err


def test_every_option_has_long_and_initials_short_form():
    for action in build_parser()._actions:
        if not action.option_strings:
            continue
        longs = [o for o in action.option_strings if o.startswith("--")]
        shorts = [o for o in action.option_strings if not o.startswith("--")]
        assert len(longs) == 1 and len(shorts) == 1, action.option_strings
        words = longs[0][2:].split("-")
        initials = "-" + "".join(w[0] for w in words)
        # Initials (--keep-audio / -ka); a one-word option may use more of the
        # word when its initial is taken (--speakers / -sp, since -s is --setup).
        one_word_prefix = len(words) == 1 and words[0].startswith(shorts[0][1:])
        assert shorts[0] == initials or one_word_prefix, (shorts, longs)
        assert action.help, f"{longs[0]} has no help text"


def test_help_lists_every_option_key_and_command():
    text = build_parser().format_help()
    for action in build_parser()._actions:
        for opt in action.option_strings:
            assert opt in text
    for syntax, _ in KEYS + COMMAND_HELP:
        assert syntax in text


def test_readme_documents_everything_in_help():
    readme = README.read_text()
    for action in build_parser()._actions:
        for opt in action.option_strings:
            assert f"`{opt}" in readme, f"{opt} missing from README"
    for syntax, _ in COMMAND_HELP:
        base = re.match(r":\w+", syntax).group(0)
        assert f"`{base}" in readme, f"{syntax} missing from README"


def test_version(capsys):
    from importlib.metadata import version

    from meeting_puck import __version__

    with pytest.raises(SystemExit) as e:
        parse("-v")
    assert e.value.code == 0
    assert __version__ == version("meeting-puck")
    assert capsys.readouterr().out.strip() == f"puck.py {__version__}"


def test_file_flag():
    a = parse("-f", "memo.m4a", "client", "call", "-sp", "2")
    assert a.file == Path("memo.m4a") and a.title == ["client", "call"] and a.speakers == 2
    assert parse("--file", "x.wav").file == Path("x.wav")


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["-f", "x.m4a", "-ka"], "--keep-audio and --max-seconds are for live"),
        (["-f", "x.m4a", "-ms", "5"], "--keep-audio and --max-seconds are for live"),
        (["-f", "/no/such/file.m4a"], "no such file"),
        (["--setup", "-f", "x.m4a"], "--setup only writes puck.toml"),
    ],
)
def test_file_misuse(capsys, argv, message):
    from meeting_puck.cli import main

    with pytest.raises(SystemExit):
        main(argv)
    assert message in capsys.readouterr().err
