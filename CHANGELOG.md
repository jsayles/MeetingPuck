# Changelog

All notable changes to Meeting Puck. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

Each release is a `vX.Y.Z` git tag with a GitHub release whose notes are that version's section below. Until 1.0.0, a minor version (0.2.0) may change commands, options, `puck.toml` keys or the transcript format; a patch version (0.1.1) only fixes things.

## [Unreleased]

## [0.3.0] - 2026-12-23

### Added

- Transcribe a recording made without the puck: `./puck.py -f memo.m4a client call` (`--file`). Reads any format macOS can (m4a, wav, mp3) and runs the same transcription, speakers and names. A speaker named from an introduction keeps that name for the whole file.
- Expect a number of speakers mid-session: `:sp 2` (also `:speakers`), the same setting as `-sp`. `:sp` alone shows the count and who is on the list, `:sp 0` removes it.
- Name a speaker before they speak: `:s2 James` when only Speaker 1 exists names the next new voice.

### Changed

- `-sp N` now means "expect N speakers": besides the cap, room is kept for them after introductions end, so someone who did not speak during introductions still gets a speaker of their own.
- With introductions off and room on the list, a new speaker needs more evidence: a voice that matches nobody at all, or one that matches nobody well and comes from a new direction.

### Fixed

- Names were picked up from the middle of sentences: "one of the leads is Maria Chen" named the speaker Maria Chen. An introduction now has to open a remark or a sentence (after at most a greeting, as in "Okay. This is Jacob" or "Hi, I'm Maria").
- Contractions and stammers became names: "I'm I'm around" named a speaker "I'm". Contractions, and one-word remarks such as "Starting.", are no longer taken as names.
- A one-word answer during introductions renamed a speaker: "What time is that?" "Eleven." made Speaker 1 "Eleven". Numbers, times of day and common one-word answers ("Noon", "Tomorrow", "Absolutely") are no longer taken as names.

## [0.2.0] - 2026-11-30

### Changed

- Ring colors: recording is now a red ring with a brighter red light toward the speaker (red means recording), and muted is a slow breathing blue ring instead of solid red. The red ring stays on when nobody is talking (the firmware's direction mode went dark). The chip's own red mute light in the middle is unchanged.
- The ring is dark when `puck.py` is not running. On exit the app turns the ring off instead of going back to the firmware's direction ring, which lit up when people talked even though nothing was recording. `--setup` saves the dark ring to the puck's flash, so it is also dark after power-up (undo with `CLEAR_CONFIGURATION 1`).

### Fixed

- A short introduction ("This is Jacob.") was labelled `Speaker ?` and its name lost. It now names a speaker, and that person's next longer remark gives them a voiceprint.

## [0.1.1] - 2026-11-30

### Added

- `--version` (`-v`) shows the version and exits.
- Transcript frontmatter records `puck_version`, the Meeting Puck version that wrote it.

## [0.1.0] - 2026-11-30

First release: a table-top meeting recorder that turns a ReSpeaker XVF3800 puck into offline Markdown transcripts on a Mac.

### Added

- `./puck.py [title words]`: record a meeting to `recordings/YYYYMMDD_HHMM[_title].md`, fully offline. Starts muted; space or the puck's button mutes and unmutes through the chip's hardware mute, and the ring shows red when muted and points at whoever is talking.
- Transcription with Parakeet TDT 0.6B v3. The default backend runs it on the Apple GPU through MLX (about 98 times real time on an M2 Max); the `onnx` backend runs the int8 model on the CPU through sherpa-onnx (about 41 times with 6 threads). Silero VAD cuts the speech into segments.
- Speaker labels by voice (NeMo TitaNet voiceprints, computed while Parakeet transcribes), with direction of arrival as the fallback for short remarks. Names are learned during introductions ("I'm Jacob"), spelled from `names.txt`, and the speaker list closes when introductions end, so strangers show as `Speaker ?`.
- vi-style command line while recording: `:s<N> <name>` names a speaker, `:sm<A> <B>` merges two, `:sls` lists them, `:note <text>` adds a timestamped note, `:q` stops, `:h` shows help.
- Options: `--setup`, `--out`, `--keep-audio` (WAV beside the transcript), `--speakers`, `--max-seconds`. Every option, key and command is in `-h` and README.md.
- `puck.toml`, written once by `--setup` and edited by hand after that: backend, ONNX threads (picked for the Mac) and provider (`cpu` or experimental `coreml`), longest segment, voiceprint threads.
- `--setup` downloads only the models the configured backend needs into `models/`; everything else lives in the project's `.venv`.
- Markdown transcript with frontmatter (title, local date and time zone, duration, model, device, speakers), pause markers and notes, written line by line so a crash keeps what was said.
- README guide to flashing the puck's USB firmware and checking it with `xvf_host.py`.

[Unreleased]: https://github.com/jsayles/MeetingPuck/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/jsayles/MeetingPuck/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/jsayles/MeetingPuck/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/jsayles/MeetingPuck/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/jsayles/MeetingPuck/releases/tag/v0.1.0
