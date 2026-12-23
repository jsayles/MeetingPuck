"""`./puck.py`: one meeting session.

Threads:
  - audio callback: copies the transcription channel into a queue, nothing else
  - main loop (this module): owns all USB control traffic (DoA, mute, button,
    LEDs), reads keys, feeds the segmenter, draws the status line
  - worker: transcribes finished segments and writes the Markdown, in order
  - voiceprint: computes each segment's TitaNet voiceprint while the worker
    transcribes it

Time is the audio clock: seconds of audio received since launch. A session
starts muted; the transcript clock starts at the first unmute (`clock.t0`), so
the first line is near 00:00:00 however long you waited.
"""

from __future__ import annotations

import datetime as dt
import queue
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
import usb.core

from meeting_puck import audio, transcribe
from meeting_puck.commands import COMMAND_HELP, CommandLine, parse, table
from meeting_puck.config import Config
from meeting_puck.keys import Keys
from meeting_puck.leds import Leds
from meeting_puck.models import SILERO_VAD, TITANET, needed, require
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


class _Clock:
    """Audio time of the first unmute. None until recording has started."""

    def __init__(self):
        self.t0: float | None = None

    def rel(self, t: float) -> float:
        return max(0.0, t - self.t0) if self.t0 is not None else 0.0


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
    cfg: Config,
    out_dir: Path,
    keep_audio: bool,
    title: str | None = None,
    max_speakers: int | None = None,
    max_seconds: float | None = None,
) -> None:
    for model in needed(cfg):
        require(model)

    xvf = XVF3800.open()
    firmware = xvf.version()
    device_index = audio.find_input()

    print(f"Loading Parakeet ({cfg.backend})...", flush=True)
    transcriber = transcribe.make(cfg)
    segmenter = Segmenter.silero(SILERO_VAD.path, audio.SAMPLE_RATE, cfg.max_segment_s)
    speakers = SpeakerMap(
        VoiceEmbedder(TITANET.path, num_threads=cfg.speaker_threads), max_speakers=max_speakers
    )

    started = dt.datetime.now().astimezone()
    path = transcript_path(out_dir, started, title)
    writer = TranscriptWriter(
        path, started, transcriber.name, f"reSpeaker XVF3800 (fw {firmware})", title
    )
    wav = None
    if keep_audio:
        wav = sf.SoundFile(path.with_suffix(".wav"), "w", audio.SAMPLE_RATE, 1, subtype="PCM_16")

    console = _Console()
    intro = threading.Event()  # introductions mode: on at start, `i` toggles
    intro.set()
    known = KnownNames.load()
    clock = _Clock()
    work: queue.Queue = queue.Queue()
    worker = threading.Thread(
        target=_worker,
        args=(work, transcriber, speakers, writer, console, intro, known, clock),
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
            if speaker is not None:
                speaker.rename(cmd.text, by_hand=True)
                console.line(f"[{hms(clock.rel(now))}] Speaker {cmd.number} is {cmd.text}")
            elif error := speakers.reserve(cmd.number, cmd.text):
                console.line(f"[{hms(clock.rel(now))}] {error}")
            else:
                console.line(
                    f"[{hms(clock.rel(now))}] Speaker {cmd.number} is {cmd.text} "
                    "(waiting for their voice)"
                )
        elif cmd.action == "speakers":
            if cmd.number is not None:
                speakers.set_expected(cmd.number)
            console.line(f"[{hms(clock.rel(now))}] {_roster(speakers)}")
        elif cmd.action == "merge":
            src = speakers.get(cmd.number)
            src_label = src.label if src else ""
            error = speakers.merge(cmd.number, cmd.target)
            if error:
                console.line(f"[{hms(clock.rel(now))}] {error}. :sls lists the speakers.")
            else:
                dst = speakers.get(cmd.target)
                console.line(f"[{hms(clock.rel(now))}] {src_label} merged into {dst.label}")
        elif cmd.action == "note":
            work.put(_Note(now, cmd.text))
        elif cmd.action == "list":
            if speakers.max_speakers is not None:
                console.line(f"  {len(speakers.speakers)} of {speakers.max_speakers} expected")
            for s in speakers.speakers:
                where = f" ~{round(s.last_angle)}°" if s.last_angle is not None else ""
                waiting = " (waiting for their voice)" if s.reserved else ""
                console.line(f"  :s{s.number}  {s.label}{where}{waiting}")
            if not speakers.speakers:
                console.line("  no speakers yet")
        elif cmd.action == "quit":
            return True
        elif cmd.action == "help":
            for row in table(COMMAND_HELP):
                console.line(row)
        elif cmd.text:
            console.line(cmd.text)
        return False

    angle, speech = 0, False

    print(f"Transcript: {path}")
    print()
    print("Commands:")
    print("[space] mute/unmute   [i] introductions on/off   [q] stop   [:] command (:h help)")
    print()
    print('Introductions are on: say your names, e.g. "I\'m Jacob". Press i when done.')
    if max_speakers is None:
        print("After that no new speakers are added; press i again if someone joins late,")
        print("or set how many to expect with :sp N.\n")
    else:
        print(f"Expecting {max_speakers} speakers: room is kept for them after introductions.")
        print("Name someone before they speak with :s2 Name; :sp N changes the count.\n")

    def t_now() -> float:
        return frames / audio.SAMPLE_RATE

    shown_muted = True  # the state last announced (LEDs, console, pause clock); starts muted

    def sync_mute(now: float) -> None:
        """Act on a mute change. Does nothing if the state has not really changed."""
        nonlocal mute_since, shown_muted
        if mute.muted == shown_muted:
            return
        shown_muted = mute.muted
        if mute.muted:
            leds.muted()
            mute_since = now
            console.line(f"[{hms(clock.rel(now))}] muted")
        else:
            leds.recording()
            if clock.t0 is None:
                clock.t0 = now  # first unmute: the transcript starts here, no pause marker
                console.line("[00:00:00] recording started")
            else:
                if mute_since is not None:
                    held_pauses.append((now, now - mute_since))
                console.line(f"[{hms(clock.rel(now))}] recording")
            mute_since = None

    try:
        leds.start()
        mute.start(muted=True)
        leds.muted()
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
                            speakers.open = False
                            console.line(f"[{hms(now)}] introductions off. {_roster(speakers)}")
                        else:
                            intro.set()
                            speakers.open = True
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
                            leds.speech(speech, now)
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
                    console.set_status(
                        status_line(
                            started=clock.t0 is not None,
                            muted=mute.muted,
                            intro=intro.is_set(),
                            t=clock.rel(now),
                            paused_s=now - (mute_since or now),
                            speech=speech,
                            angle=angle,
                        )
                    )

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
        if mute_since is not None and clock.t0 is not None:
            work.put(_Pause(now - mute_since))
        work.put(None)
        console.set_status("Finishing transcription...")
        worker.join()
        if clock.t0 is None:
            writer.discard()  # never unmuted: nothing was recorded
            if wav is not None:
                wav.close()
                path.with_suffix(".wav").unlink(missing_ok=True)
        else:
            writer.close(
                duration=clock.rel(now),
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

    if clock.t0 is None:
        print("\r\033[KNothing recorded.")
        return
    print(f"\r\033[KSaved {path} ({hms(clock.rel(now))})")
    if wav is not None:
        print(f"Audio {path.with_suffix('.wav')}")
    if speakers.speakers:
        print("Speakers: " + ", ".join(s.label for s in speakers.speakers))
    if recovered or usb_failures:
        print(f"USB: {recovered} errors recovered by retry, {usb_failures} reads skipped")


FILE_CHUNK_S = 0.5  # file mode: audio fed to the segmenter per step
FILE_QUEUE = 2  # file mode: segments waiting for the worker, so progress tracks real work


def file_started(src: Path, duration: float) -> dt.datetime:
    """When a recording began: its modification time minus its length. Recorders
    stamp the file when they save it, so this is a close guess, not a fact."""
    saved = dt.datetime.fromtimestamp(src.stat().st_mtime).astimezone()
    return saved - dt.timedelta(seconds=duration)


def transcribe_file(
    cfg: Config,
    src: Path,
    out_dir: Path,
    title: str | None = None,
    max_speakers: int | None = None,
) -> None:
    """Transcribe a recorded audio file through the same pipeline as a live session.
    No puck: no mute, no LEDs, no direction. Introductions stay on throughout, and a
    speaker's first name sticks."""
    for model in needed(cfg):
        require(model)

    print(f"Reading {src}...", flush=True)
    samples = audio.load_file(src)
    duration = len(samples) / audio.SAMPLE_RATE

    print(f"Loading Parakeet ({cfg.backend})...", flush=True)
    transcriber = transcribe.make(cfg)
    segmenter = Segmenter.silero(SILERO_VAD.path, audio.SAMPLE_RATE, cfg.max_segment_s)
    speakers = SpeakerMap(
        VoiceEmbedder(TITANET.path, num_threads=cfg.speaker_threads), max_speakers=max_speakers
    )

    started = file_started(src, duration)
    path = transcript_path(out_dir, started, title)
    writer = TranscriptWriter(path, started, transcriber.name, f"audio file {src.name}", title)

    console = _Console()
    intro = threading.Event()
    intro.set()
    known = KnownNames.load()
    clock = _Clock()
    clock.t0 = 0.0  # transcript time is file time
    work: queue.Queue = queue.Queue(maxsize=FILE_QUEUE)
    worker = threading.Thread(
        target=_worker,
        args=(work, transcriber, speakers, writer, console, intro, known, clock, True),
        daemon=True,
    )
    worker.start()

    step = int(FILE_CHUNK_S * audio.SAMPLE_RATE)
    stopped_at: float | None = None
    try:
        for i in range(0, len(samples), step):
            for seg in segmenter.feed(samples[i : i + step]):
                console.set_status(f"Transcribing {hms(seg.start)} of {hms(duration)}")
                work.put(_Line(seg, []))
        for seg in segmenter.flush():
            work.put(_Line(seg, []))
    except KeyboardInterrupt:
        stopped_at = segmenter.processed
    finally:
        work.put(None)
        console.set_status("Finishing transcription...")
        worker.join()
        writer.close(
            duration=stopped_at if stopped_at is not None else duration,
            speakers=[s.label for s in speakers.speakers],
            renames={old: new for s in speakers.speakers for old, new in s.renames().items()},
        )

    stopped = f", stopped at {hms(stopped_at)}" if stopped_at is not None else ""
    print(f"\r\033[KSaved {path} ({hms(duration)}{stopped})")
    if speakers.speakers:
        print("Speakers: " + ", ".join(s.label for s in speakers.speakers))


def _roster(speakers: SpeakerMap) -> str:
    """One line on the speaker list: who is on it, and whether there is room."""
    names = ", ".join(s.label + (" (waiting)" if s.reserved else "") for s in speakers.speakers)
    who = f"Speakers: {names or 'nobody yet'}."
    room = speakers.room
    if room is None:
        if speakers.open:
            return f"{who} New voices can join (introductions on)."
        return f"{who} No new speakers until you press i again or set :sp N."
    expected = f"{speakers.max_speakers} expected"
    if room:
        return f"{who} {expected}, room for {room} more."
    return f"{who} {expected}, no room for more (:sp N changes it)."


def status_line(
    started: bool, muted: bool, intro: bool, t: float, paused_s: float, speech: bool, angle: int
) -> str:
    """The bottom line. Fixed columns so nothing jumps:

    MUTED   00:00:00  press space to start recording
    INTRO   00:00:12  speech 233°
    RECORD  00:04:51  quiet
    MUTED   00:05:02  paused 11s

    INTRO means recording with introductions on. MUTED wins over INTRO.
    """
    if muted:
        state = "MUTED"
        detail = f"paused {human(paused_s)}" if started else "press space to start recording"
    else:
        state = "INTRO" if intro else "RECORD"
        detail = f"speech {angle:3d}°" if speech else "quiet"
    return f"{state:<6}  {hms(t)}  {detail:<11}"


def _angles(doa_log, seg: Segment) -> list[float]:
    """DoA readings during the segment where the chip also heard speech."""
    return [a for t, a, sp in doa_log if seg.start <= t <= seg.end and sp]


def _worker(
    work, transcriber, speakers, writer, console, intro, known, clock, keep_names=False
) -> None:
    # One thread, so the TitaNet extractor is only ever used from one place.
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="voiceprint") as voices:
        _work_loop(
            work, transcriber, speakers, writer, console, intro, known, clock, voices, keep_names
        )


def _work_loop(
    work, transcriber, speakers, writer, console, intro, known, clock, voices, keep_names=False
) -> None:
    """keep_names (file mode): a speaker who has a name keeps it. Introductions stay on
    for a whole file, so a later "name" is far more likely a mention than a correction."""
    while (item := work.get()) is not None:
        try:
            if isinstance(item, _Pause):
                console.line(writer.paused(item.seconds))
                continue
            if isinstance(item, _Note):
                console.line(writer.note(clock.rel(item.t), item.text))
                continue
            seg = item.segment
            # The voiceprint (TitaNet, CPU) runs while Parakeet transcribes.
            voice = voices.submit(speakers.voiceprint, seg.samples, audio.SAMPLE_RATE)
            text = transcriber.transcribe(seg.samples, audio.SAMPLE_RATE)
            if not text:
                voice.cancel()
                continue
            speakers.open = intro.is_set()  # the roster is open only during introductions
            who = speakers.assign_voice(voice.result(), seg.start, item.angles)
            heard = extract_name(text) if intro.is_set() else None
            when = hms(clock.rel(seg.start))
            if heard and who.speaker is None:
                # Too short for a voiceprint and nobody near: a named placeholder.
                name = known.snap(heard)
                who = speakers.introduce(name, seg.start, item.angles)
                if who.speaker is not None:
                    console.line(f"[{when}] {who.speaker.default_label} is {name}")
            elif heard and not (keep_names and who.speaker.name):
                name = known.snap(heard)
                if name != who.speaker.name and who.speaker.rename(name):
                    console.line(f"[{when}] {who.speaker.default_label} is {name}")
            plain = writer.line(clock.rel(seg.start), who.label, text)
            console.line(f"{plain}   ({who.detail})")
        except Exception as e:  # keep going; one bad segment must not end the meeting
            where = hms(clock.rel(item.segment.start)) if isinstance(item, _Line) else "?"
            console.line(f"(segment at {where} failed: {e})")
