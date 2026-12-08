from meeting_puck.names import KnownNames, extract_name


def test_introductions():
    assert extract_name("Okay. This is Jacob Sales.") == "Jacob Sales"
    assert extract_name("Hi, I'm Maria and I run ops.") == "Maria"
    assert extract_name("My name is Ana López.") == "Ana López"
    assert extract_name("Jacob Sayles.") == "Jacob Sayles"
    assert extract_name("Hello, Priya!") == "Priya"
    assert extract_name("Um, I'm Priya.") == "Priya"
    assert extract_name("Yeah. Hi, this is Priya from Chicago.") == "Priya"
    assert extract_name("Thanks for joining. My name is Priya.") == "Priya"


def test_not_introductions():
    for text in [
        "I'm sorry, can you repeat that?",
        "This is great.",
        "I'm Okay with that.",
        "This is Tuesday's agenda.",
        "This is Jacob's laptop.",
        "Okay.",
        "Do you recognize me as Jacob Sales?",
        "I am not sure.",
        "I",
        "I.",
        "This is I.",
        # One-word answers that Parakeet capitalizes: "What time is that?" "Eleven."
        "Eleven.",
        "Eleven thirty.",
        "Two.",
        "Noon.",
        "Tomorrow.",
        "Absolutely.",
        # Patterns seen in a real meeting (2026-12-08): a mention, a stammer, a one-word remark.
        "basically one of the people spearheading all of this is Maria Chen from the library.",
        "And so I'm I'm around as well.",
        "Whenever I'm I'm online I just put it on.",
        "I'm.",
        "Starting.",
        "I'll.",
        "We're Done.",
    ]:
        assert extract_name(text) is None, text


def test_known_names_fix_spelling():
    known = KnownNames(["Jacob Sayles", "# comment", "", "Maria Chen"])
    assert known.snap("Jacob Sales") == "Jacob Sayles"
    assert known.snap("Jacob") == "Jacob Sayles"
    assert known.snap("Maria") == "Maria Chen"
    assert known.snap("Priya") == "Priya"


def test_no_list_keeps_heard_name():
    assert KnownNames([]).snap("Jacob Sales") == "Jacob Sales"
