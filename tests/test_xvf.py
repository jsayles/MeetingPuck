"""Encoding tests for the XVF3800 control protocol. No device needed."""

import pytest

from meeting_puck.xvf import COMMANDS, decode, encode, reply_length


def test_version_reply_length():
    assert reply_length(COMMANDS["VERSION"]) == 4  # status + 3 x uint8


def test_doa_decode():
    assert decode(COMMANDS["DOA_VALUE"], bytes([0x13, 0x01, 0x01, 0x00])) == (275, 1)


def test_gpo_write_encode():
    assert encode(COMMANDS["GPO_WRITE_VALUE"], (30, 1)) == bytes([30, 1])


def test_led_color_encode():
    assert encode(COMMANDS["LED_COLOR"], (0x00FF00,)) == bytes([0x00, 0xFF, 0x00, 0x00])


def test_wrong_value_count():
    with pytest.raises(ValueError):
        encode(COMMANDS["GPO_WRITE_VALUE"], (30,))
