from meeting_puck.commands import ESC, CommandLine, parse


def keys(text):
    return list(text)


def test_parse_name():
    c = parse("s2 Katie Smith")
    assert (c.action, c.number, c.text) == ("name", 2, "Katie Smith")
    assert parse("s 3 Bo").number == 3


def test_parse_speakers():
    assert (parse("sp").action, parse("sp").number) == ("speakers", None)
    assert (parse("sp 2").action, parse("sp 2").number) == ("speakers", 2)
    assert parse("speakers 3").number == 3 and parse("speakers").action == "speakers"
    assert parse("sp 0").number == 0
    assert parse("sp two").action == "error"
    assert parse("s2 Katie").action == "name"  # :s<N> is unchanged


def test_parse_others():
    assert parse("sls").action == "list"
    assert parse("ls").action == "error"  # speaker commands all start with s
    assert parse("q").action == "quit"
    assert parse("h").action == "help"
    assert parse("s2").action == "error"
    assert parse("frobnicate").action == "error"


def test_type_and_enter():
    cl = CommandLine()
    cl.open()
    lines, rest = cl.feed(keys("s2 Katie\r q"))
    assert lines == ["s2 Katie"]
    assert rest == [" ", "q"]  # keys after Enter go back to normal handling
    assert not cl.active


def test_space_and_q_are_text_while_typing():
    cl = CommandLine()
    cl.open()
    lines, _ = cl.feed(keys("s1 Jo q"))
    assert lines == [] and cl.prompt == ":s1 Jo q"


def test_escape_cancels_and_arrows_are_ignored():
    cl = CommandLine()
    cl.open()
    cl.feed(keys("s2") + [ESC, "[", "A"] + keys(" Ann"))
    assert cl.active and cl.buffer == "s2 Ann"
    lines, _ = cl.feed([ESC])
    assert lines == [] and not cl.active


def test_backspace():
    cl = CommandLine()
    cl.open()
    cl.feed(keys("s2 Kat") + ["\x7f"])
    assert cl.buffer == "s2 Ka"
    cl.feed(["\x7f"] * 5)
    assert cl.buffer == "" and cl.active
    cl.feed(["\x7f"])
    assert not cl.active  # backspace on an empty line closes it


def test_parse_merge_and_note():
    c = parse("sm3 1")
    assert (c.action, c.number, c.target) == ("merge", 3, 1)
    assert parse("sm 3 1").target == 1
    assert parse("sm3").action == "error"
    assert parse("m3 1").action == "error"
    n = parse("note decision: ship Friday")
    assert (n.action, n.text) == ("note", "decision: ship Friday")
    assert parse("note").action == "error"
