"""Control the XMOS XVF3800 on the ReSpeaker puck over USB.

The chip takes vendor control transfers on endpoint 0:
  read:  IN,  wValue = 0x80 | cmdid, wIndex = resid, reply = status byte + payload
  write: OUT, wValue = cmdid,        wIndex = resid, data = payload
All values are little-endian. Status 0 means OK, 64 means "busy, ask again".

Command IDs come from Seeed's documented command table (firmware v2.1.1).
Only the commands this project uses are listed. Add more from
`vendor/.../python_control/xvf_host.py -l` as needed.
"""

from __future__ import annotations

import errno
import struct
import time
from dataclasses import dataclass

import libusb_package
import usb.core
import usb.util

VID = 0x2886
PID = 0x001A

_STATUS_OK = 0
_STATUS_RETRY = 64
_MAX_RETRIES = 100
_IO_RETRIES = 3
_TIMEOUT_MS = 1000

_REQ_IN = usb.util.CTRL_IN | usb.util.CTRL_TYPE_VENDOR | usb.util.CTRL_RECIPIENT_DEVICE
_REQ_OUT = usb.util.CTRL_OUT | usb.util.CTRL_TYPE_VENDOR | usb.util.CTRL_RECIPIENT_DEVICE

_STRUCT = {"uint8": "B", "uint16": "H", "uint32": "I", "int32": "i", "float": "f", "radians": "f"}

# Pin indexes inside GPO_READ_VALUES / GPI_READ_VALUES.
GPO_MUTE_INDEX = 1  # X0D30: high = mics muted at the chip, red LED on
GPO_MUTE_PIN = 30
GPI_BUTTON_INDEX = 0  # X1D09: onboard mute button, 1 = released

# LED_EFFECT modes.
LED_OFF, LED_BREATH, LED_RAINBOW, LED_SINGLE, LED_DOA, LED_RING = range(6)


@dataclass(frozen=True)
class Command:
    resid: int
    cmdid: int
    count: int
    type: str
    access: str  # "ro", "wo" or "rw"


COMMANDS: dict[str, Command] = {
    "VERSION": Command(48, 0, 3, "uint8", "ro"),
    "SAVE_CONFIGURATION": Command(48, 9, 1, "uint8", "wo"),
    "CLEAR_CONFIGURATION": Command(48, 10, 1, "uint8", "wo"),
    "AEC_AZIMUTH_VALUES": Command(33, 75, 4, "radians", "ro"),
    "AEC_SPENERGY_VALUES": Command(33, 80, 4, "float", "ro"),
    "AUDIO_MGR_SELECTED_AZIMUTHS": Command(35, 11, 2, "radians", "ro"),
    "GPO_READ_VALUES": Command(20, 0, 5, "uint8", "ro"),
    "GPO_WRITE_VALUE": Command(20, 1, 2, "uint8", "wo"),
    "LED_EFFECT": Command(20, 12, 1, "uint8", "rw"),
    "LED_BRIGHTNESS": Command(20, 13, 1, "uint8", "rw"),
    "LED_SPEED": Command(20, 15, 1, "uint8", "rw"),
    "LED_COLOR": Command(20, 16, 1, "uint32", "rw"),
    "LED_DOA_COLOR": Command(20, 17, 2, "uint32", "rw"),
    "DOA_VALUE": Command(20, 18, 2, "uint16", "ro"),
    "LED_RING_COLOR": Command(20, 19, 12, "uint32", "rw"),
    "GPI_READ_VALUES": Command(36, 0, 3, "uint8", "ro"),
    "GPI_EVENT_PENDING_ALL": Command(36, 7, 1, "uint32", "ro"),
    "MUTE_FUNCTION_ENABLE": Command(36, 8, 1, "uint8", "rw"),
}


class DeviceNotFound(RuntimeError):
    pass


def encode(cmd: Command, values: tuple[int | float, ...]) -> bytes:
    if len(values) != cmd.count:
        raise ValueError(f"expected {cmd.count} value(s), got {len(values)}")
    return struct.pack("<" + _STRUCT[cmd.type] * cmd.count, *values)


def decode(cmd: Command, payload: bytes) -> tuple[int | float, ...]:
    return struct.unpack("<" + _STRUCT[cmd.type] * cmd.count, payload)


def reply_length(cmd: Command) -> int:
    return 1 + struct.calcsize("<" + _STRUCT[cmd.type] * cmd.count)


class XVF3800:
    def __init__(self, dev: usb.core.Device):
        self.dev = dev
        self.io_errors = 0  # transient USB errors that a retry recovered from

    @classmethod
    def open(cls) -> XVF3800:
        # libusb comes from the libusb-package wheel, not from Homebrew.
        backend = libusb_package.get_libusb1_backend()
        dev = usb.core.find(idVendor=VID, idProduct=PID, backend=backend)
        if dev is None:
            raise DeviceNotFound(
                "ReSpeaker XVF3800 not found on USB. Use the port next to the headphone jack, "
                "and check it runs USB firmware (see README)."
            )
        return cls(dev)

    def close(self) -> None:
        usb.util.dispose_resources(self.dev)

    def __enter__(self) -> XVF3800:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # Raw access

    def read(self, name: str) -> tuple[int | float, ...]:
        cmd = COMMANDS[name]
        if cmd.access == "wo":
            raise ValueError(f"{name} is write-only")
        length = reply_length(cmd)
        for _ in range(_MAX_RETRIES):
            reply = bytes(self._transfer(_REQ_IN, 0x80 | cmd.cmdid, cmd.resid, length))
            status = reply[0]
            if status == _STATUS_OK:
                return decode(cmd, reply[1:])
            if status != _STATUS_RETRY:
                raise RuntimeError(f"{name}: device returned status {status}")
            time.sleep(0.01)
        raise RuntimeError(f"{name}: device still busy after {_MAX_RETRIES} retries")

    def write(self, name: str, *values: int | float) -> None:
        cmd = COMMANDS[name]
        if cmd.access == "ro":
            raise ValueError(f"{name} is read-only")
        self._transfer(_REQ_OUT, cmd.cmdid, cmd.resid, encode(cmd, values))

    def _transfer(self, request_type: int, value: int, index: int, data_or_length):
        """One control transfer, retried on a transient USB I/O error.

        Seen once on 2026-11-29: a single read failed with LIBUSB_ERROR_IO while
        audio streamed, and the device kept working. Retrying covers that.
        """
        for attempt in range(_IO_RETRIES + 1):
            try:
                return self.dev.ctrl_transfer(
                    request_type, 0, value, index, data_or_length, _TIMEOUT_MS
                )
            except usb.core.USBError as e:
                if e.errno != errno.EIO or attempt == _IO_RETRIES:
                    raise
                self.io_errors += 1
                time.sleep(0.02)

    # Helpers

    def version(self) -> str:
        return ".".join(str(v) for v in self.read("VERSION"))

    def doa(self) -> tuple[int, bool]:
        """Direction of arrival in degrees (0 to 359) and the chip's speech flag."""
        angle, speech = self.read("DOA_VALUE")
        return int(angle), bool(speech)

    def speech_energy(self) -> tuple[float, ...]:
        """Speech energy per beam: beam 1, beam 2, free-running, auto-select. Above 0 = speech."""
        return self.read("AEC_SPENERGY_VALUES")

    def is_muted(self) -> bool:
        """State of the mute line (GPO X0D30)."""
        return self.read("GPO_READ_VALUES")[GPO_MUTE_INDEX] == 1

    def set_muted(self, muted: bool) -> None:
        self.write("GPO_WRITE_VALUE", GPO_MUTE_PIN, 1 if muted else 0)

    def button_down(self) -> bool:
        """True while the onboard mute button is held (X1D09 reads 0 when pressed)."""
        return self.read("GPI_READ_VALUES")[GPI_BUTTON_INDEX] == 0
