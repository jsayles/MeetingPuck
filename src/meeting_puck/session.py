"""`puck record`: one meeting session.

Threads:
  - audio callback: copies the transcription channel into a queue, nothing else
  - main loop (this module): owns all USB control traffic (DoA, mute, button,
    LEDs), reads keys, feeds the segmenter, draws the status line
  - worker: transcribes finished segments and writes the Markdown, in order

Time is the audio clock: seconds of audio received since the session started.
"""

from __future__ import annotations

import datetime as dt
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
import usb.core

from meeting_puck import audio
from meeting_puck.commands import HELP, CommandLine, parse
from meeting_puck.keys import Keys
from meeting_puck.leds import Leds
from meeting_puck.models import PARAKEET, SILERO_VAD, TITANET, require
from meeting_puck.mute import MuteController
from meeting_puck.names import KnownNames, extract_name
from meeting_puck.segmenter import Segment, Segmenter
from meeting_puck.speakers import SpeakerMap, VoiceEmbedder
from meeting_puck.writer import TranscriptWriter, hms, human, transcript_path
from meeting_puck.xvf import XVF3800

TICK_S = 0.05  # main loop: button and keys every tick
DOA_EVERY = 2  # DoA every 2nd tick (10 Hz)
REFRESH_EVERY = 10  # re-read the mute line every 10th tick
STATUS_EVERY_S = 0.5
PAUSE_SETTLE_S = 1.2  # wait for pre-mute speech to leave the segmenter


@dataclass
class _Line:
    segment: Segment
    angles: list[float]


@dataclass
class _Pause:
    seconds: float


@dataclass
class _Note:
    t: float
    text: str


class _Console:
    """Transcript lines scroll up; one status line stays at the bottom."""

    def __init__(self):
        self.lock = threading.Lock()
        self.status = ""

    def line(self, text: str) -> None:
        with self.lock:
            print(f"\r\033[K{text}\n{self.status}", end="", flush=True)

    def set_status(self, text: str) -> None:
        with self.lock:
            self.status = text
            print(f"\r\033[K{text}", end="", flush=True)


def run(
    out_dir: Path,
    keep_audio: bool,
    max_speakers: int | None = None,
    max_seconds: float | None = None,
) -> None:
    require(SILERO_VAD)
    require(PARAKEET)
    require(TITANET)

    xvf = XVF3800.open()
    firmware = xvf.version()
    device_index = audio.find_input()

    print("Loading Parakeet...", flush=True)
    from meeting_puck.transcribe.parakeet import Parakeet

    transcriber = Parakeet()
    segmenter = Segmenter.silero(SILERO_VAD.path, audio.SAMPLE_RATE)
    speakers = SpeakerMap(VoiceEmbedder(TITANET.path), max_speakers=max_speakers)

    started = dt.datetime.now()
    path = transcript_path(out_dir, started)
    writer = TranscriptWriter(path, started, transcriber.name, f"reSpeaker XVF3800 (fw {firmware})")
    wav = None
    if keep_audio:
        wav = sf.SoundFile(path.with_suffix(".wav"), "w", audio.SAMPLE_RATE, 1, subtype="PCM_16")

    console = _Console()
    intro = threading.Event()  # introductions mode: on at start, `i` toggles
    intro.set()
    known = KnownNames.load()
    work: queue.Queue = queue.Queue()
    worker = threading.Thread(
        target=_worker,
        args=(work, transcriber, speakers, writer, console, intro, known),
        daemon=True,
    )
    worker.start()

    blocks: queue.Queue = queue.Queue()
    ch = audio.TRANSCRIBE_CHANNEL

    def callback(indata, _frames, _time_info, _status):
        blocks.put(indata[:, ch].copy())

    mute = MuteController(xvf)
    leds = Leds(xvf)
    doa_log: deque[tuple[float, int, bool]] = deque(maxlen=1200)  # about 2 min at 10 Hz
    frames = 0
    mute_since: float | None = None
    held_pauses: list[tuple[float, float]] = []  # (unmute time, paused seconds)
    usb_failures = 0
    last_status = 0.0
    cmdline = CommandLine()

    def run_command(line: str, now: float) -> bool:
        """Run one `:` command. Returns True to stop recording."""
        cmd = parse(line)
        if cmd.action == "name":
            speaker = speakers.get(cmd.number)
            if speaker is None:
                known_list = ", ".join(s.default_label for s in speakers.speakers) or "none yet"
                console.line(f"[{hms(now)}] No Speaker {cmd.number} (known: {known_list})")
            else:
                speaker.rename(cmd.text, by_hand=True)
                console.line(f"[{hms(now)}] Speaker {cmd.number} is {cmd.text}")
        elif cmd.action == "merge":
            src = speakers.get(cmd.number)
            src_label = src.label if src else ""
            error = speakers.merge(cmd.number, cmd.target)
            if error:
                console.line(f"[{hms(now)}] {error}. :sls lists the speakers.")
            else:
                dst = speakers.get(cmd.target)
                console.line(f"[{hms(now)}] {src_label} merged into {dst.label}")
        elif cmd.action == "note":
            work.put(_Note(now, cmd.text))
        elif cmd.action == "list":
            for s in speakers.speakers:
                where = f" ~{round(s.last_angle)}°" if s.last_angle is not None else ""
                console.line(f"  :s{s.number}  {s.label}{where}")
            if not speakers.speakers:
                console.line("  no speakers yet")
        elif cmd.action == "quit":
            return True
        elif cmd.action == "help":
            console.line(HELP)
        elif cmd.text:
            console.line(cmd.text)
        return False

    angle, speech = 0, False

    print(f"Recording to {path}")
    print("[space] mute/unmute   [i] introductions on/off   [q] stop   [:] command (:h help)")
    print('Introductions are on: say your names, e.g. "I\'m Jacob". Press i when done.')
    print("After that no new speakers are added; press i again if someone joins late.\n")

    def t_now() -> float:
        return frames / audio.SAMPLE_RATE

    shown_muted = False  # the state last announced (LEDs, console, pause clock)

    def sync_mute(now: float) -> None:
        """Act on a mute change. Does nothing if the state has not really changed."""
        nonlocal mute_since, shown_muted
        if mute.muted == shown_muted:
            return
        shown_muted = mute.muted
        if mute.muted:
            leds.muted()
            mute_since = now
            console.line(f"[{hms(now)}] muted")
        else:
            leds.recording()
            if mute_since is not None:
                held_pauses.append((now, now - mute_since))
            mute_since = None
            console.line(f"[{hms(now)}] recording")

    try:
        leds.start()
        mute.start()
        leds.recording()
        with (
            Keys() as keys,
            sd.InputStream(
                device=device_index,
                channels=audio.CHANNELS,
                samplerate=audio.SAMPLE_RATE,
                dtype="float32",
                callback=callback,
            ),
        ):
            tick = 0
            stop = False
            while not stop:
                time.sleep(TICK_S)
                tick += 1

                # Audio in, segments out.
                chunks = []
                while not blocks.empty():
                    chunks.append(blocks.get_nowait())
                if chunks:
                    data = np.concatenate(chunks)
                    if mute.muted:
                        data = np.zeros_like(data)  # muted means nothing is kept
                    frames += len(data)
                    if wav is not None:
                        wav.write(data)
                    for seg in segmenter.feed(data):
                        work.put(_Line(seg, _angles(doa_log, seg)))
                now = t_now()

                # Pause markers, once the speech before the mute is through.
                while held_pauses and segmenter.processed >= held_pauses[0][0] + PAUSE_SETTLE_S:
                    work.put(_Pause(held_pauses.pop(0)[1]))

                # Keys.
                pending = keys.read()
                while pending:
                    if cmdline.active:
                        lines, pending = cmdline.feed(pending)
                        for line in lines:
                            if run_command(line, now):
                                stop = True
                        last_status = -1.0  # redraw the status line now
                        continue
                    key, pending = pending[0], pending[1:]
                    if key == ":":
                        cmdline.open()
                        last_status = -1.0
                    elif key == " ":
                        mute.toggle()
                        sync_mute(now)
                    elif key in ("i", "I"):
                        if intro.is_set():
                            intro.clear()
                            roster = ", ".join(s.label for s in speakers.speakers) or "nobody"
                            console.line(
                                f"[{hms(now)}] introductions off. Speakers: {roster}. "
                                "No new speakers until you press i again."
                            )
                        else:
                            intro.set()
                            console.line(f"[{hms(now)}] introductions on: new voices can join")
                    elif key in ("q", "Q"):
                        stop = True

                # Puck: button, DoA, mute line.
                try:
                    if mute.poll_button() and mute.muted:
                        segmenter.discard_recent()  # drop the button thump
                    sync_mute(now)
                    if tick % DOA_EVERY == 0:
                        angle, speech = xvf.doa()
                        if not mute.muted:
                            doa_log.append((now, angle, speech))
                    if tick % REFRESH_EVERY == 0:
                        mute.refresh()
                        sync_mute(now)
                except usb.core.USBError as e:
                    usb_failures += 1
                    console.line(f"[{hms(now)}] USB read failed ({e}), continuing")

                if cmdline.active:
                    if last_status < 0:
                        console.set_status(cmdline.prompt)
                        last_status = now
                elif now - last_status >= STATUS_EVERY_S or last_status < 0:
                    last_status = now
                    if mute.muted:
                        status = f"MUTED  {hms(now)}  paused {human(now - (mute_since or now))}"
                    else:
                        talk = f"speech {angle:3d}°" if speech else "quiet"
                        status = f"REC    {hms(now)}  {talk}"
                    if intro.is_set():
                        status += "  INTRO"
                    console.set_status(status)

                if max_seconds is not None and now >= max_seconds:
                    stop = True
    except KeyboardInterrupt:
        pass
    finally:
        now = t_now()
        for seg in segmenter.flush():
            work.put(_Line(seg, _angles(doa_log, seg)))
        for _, seconds in held_pauses:
            work.put(_Pause(seconds))
        if mute_since is not None:
            work.put(_Pause(now - mute_since))
        work.put(None)
        console.set_status("Finishing transcription...")
        worker.join()
        writer.close(
            duration=now,
            speakers=[s.label for s in speakers.speakers],
            renames={old: new for s in speakers.speakers for old, new in s.renames().items()},
        )
        if wav is not None:
            wav.close()
        for step in (leds.stop, mute.stop):
            try:
                step()
            except usb.core.USBError as e:
                print(f"\nCould not restore the puck ({e}). Unplug and replug it.")
        recovered = xvf.io_errors
        xvf.close()

    print(f"\r\033[KSaved {path} ({hms(now)})")
    if wav is not None:
        print(f"Audio {path.with_suffix('.wav')}")
    if speakers.speakers:
        print("Speakers: " + ", ".join(s.label for s in speakers.speakers))
    if recovered or usb_failures:
        print(f"USB: {recovered} errors recovered by retry, {usb_failures} reads skipped")


def _angles(doa_log, seg: Segment) -> list[float]:
    """DoA readings during the segment where the chip also heard speech."""
    return [a for t, a, sp in doa_log if seg.start <= t <= seg.end and sp]


def _worker(work, transcriber, speakers, writer, console, intro, known) -> None:
    while (item := work.get()) is not None:
        try:
            if isinstance(item, _Pause):
                console.line(writer.paused(item.seconds))
                continue
            if isinstance(item, _Note):
                console.line(writer.note(item.t, item.text))
                continue
            text = transcriber.transcribe(item.segment.samples, audio.SAMPLE_RATE)
            if not text:
                continue
            seg = item.segment
            speakers.open = intro.is_set()  # the roster is open only during introductions
            who = speakers.assign(seg.samples, audio.SAMPLE_RATE, seg.start, item.angles)
            if intro.is_set() and who.speaker is not None and (heard := extract_name(text)):
                name = known.snap(heard)
                if name != who.speaker.name and who.speaker.rename(name):
                    console.line(f"[{hms(seg.start)}] {who.speaker.default_label} is {name}")
            md = writer.line(seg.start, who.label, text)
            console.line(f"{md}   ({who.detail})")
        except Exception as e:  # keep going; one bad segment must not end the meeting
            where = hms(item.segment.start) if isinstance(item, _Line) else "?"
            console.line(f"(segment at {where} failed: {e})")
