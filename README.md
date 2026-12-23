# Meeting Puck

A table-top meeting recorder. A Seeed ReSpeaker XVF3800 USB 4-Mic Array plugs into a Mac over USB. A Python app on the Mac records the processed audio, transcribes it locally (fully offline), and writes Markdown transcripts. The XMOS XVF3800 chip on the board does the audio processing (beamforming, echo cancellation, noise suppression, direction of arrival, voice activity, LED ring, mute).


## Hardware

- Seeed ReSpeaker XVF3800 USB 4-Mic Array with the XIAO ESP32-S3 attached, in the Seeed case.
- V1 does not use the XIAO ESP32-S3. Leave its flash alone.

### The two USB-C ports

The puck has two USB-C ports. Only one is for the Mac.

| Port | Where | Shows up on the Mac as |
|---|---|---|
| XMOS (use this one) | Next to the 3.5 mm headphone jack | `reSpeaker XVF3800 4-Mic Array`, Seeed Studio, vendor `0x2886` |
| XIAO ESP32-S3 (not this one) | On the small XIAO module | `USB JTAG/serial debug unit`, Espressif, vendor `0x303a` |

To see what is connected:

```sh
system_profiler SPUSBHostDataType
```

On current macOS, `system_profiler SPUSBDataType` prints nothing even when devices are attached. Use `SPUSBHostDataType`.

## Flashing the USB firmware

The puck needs Seeed's **USB** firmware, v2.1.1 or later. The XIAO bundle can ship with I2S firmware instead. With I2S firmware, nothing shows up on the Mac when you plug into the XMOS port, even with a good cable.

v2.1.1 matters for this project: it is the first version that lets the Mac read the hardware mute button over USB (`GPI_READ_VALUES`, `GPI_EVENT_PENDING`, `MUTE_FUNCTION_ENABLE`).

Flashing writes only the XMOS chip. It does not touch the XIAO. The board keeps a separate factory recovery image, which flashing does not overwrite, so Safe Mode is always available if something goes wrong.

### 1. One-time setup

Install `dfu-util` (the only tool this needs on the host):

```sh
brew install dfu-util
```

Get Seeed's repo, which holds the firmware files. Clone it rather than downloading single files with "Save as" from GitHub, which Seeed warns can corrupt them.

```sh
git clone --depth 1 https://github.com/respeaker/reSpeaker_XVF3800_USB_4MIC_ARRAY.git
```

The USB firmware is in `reSpeaker_XVF3800_USB_4MIC_ARRAY/xmos_firmwares/usb/`. Read its `readme.md` for the changelog. There are three builds:

| File | Audio |
|---|---|
| `respeaker_xvf3800_usb_dfu_firmware_v2.1.1.bin` | 2 channels, 16 kHz. **Use this one.** |
| `respeaker_xvf3800_usb_dfu_firmware_v2.1.1_48k2ch.bin` | 2 channels, 48 kHz |
| `respeaker_xvf3800_usb_dfu_firmware_v2.1.1_16k6ch.bin` | 6 channels, 16 kHz (2 processed plus 4 raw mics) |

The unlabeled file is not documented, but after flashing it the Mac reports 2 input channels at 16 kHz. Speech models want 16 kHz, so nothing needs resampling.

### 2. Put the puck in Safe Mode

1. Unplug the USB cable from the puck (the port next to the headphone jack). Leave the other end in the Mac. The puck goes dark.
2. Press and hold the **mute button**. It is the button that normally turns the ring dark and lights a red light in the middle.
3. Keep holding it and plug the cable back in.
4. The **red light in the middle blinks**. Let go of the button.

A steady red light (with the ring dark) is normal mute, not Safe Mode. If you see that, you pressed the button too late. Unplug and try again, holding the button before the cable goes in.

### 3. Check the Mac can see it

```sh
dfu-util -l
```

You should see three entries for `2886:001a`:

```
Found DFU: [2886:001a] ... alt=2, name="reSpeaker DFU DataPartition", ...
Found DFU: [2886:001a] ... alt=1, name="reSpeaker DFU Upgrade", ...
Found DFU: [2886:001a] ... alt=0, name="reSpeaker DFU Factory", ...
```

Flashing goes to `alt=1` ("Upgrade"). Leave `alt=0` ("Factory", the recovery image) and `alt=2` alone.

### 4. Flash

From the `xmos_firmwares/usb/` folder:

```sh
dfu-util -R -e -a 1 -D respeaker_xvf3800_usb_dfu_firmware_v2.1.1.bin
```

It takes under a minute. Do not unplug the puck while it runs. The `-R` flag restarts the puck when it finishes.

Expected output ends with:

```
Download done.
DFU state(7) = dfuMANIFEST, status(0) = No error condition is present
DFU state(2) = dfuIDLE, status(0) = No error condition is present
Done!
Resetting USB to switch back to Run-Time mode
```

This warning is expected and harmless. Seeed's files do not include the optional DFU suffix:

```
dfu-util: Warning: Invalid DFU suffix signature
```

### 5. Check it worked

The puck should appear as an audio input with 2 channels at 16 kHz:

```sh
system_profiler SPAudioDataType | grep -A6 reSpeaker
```

```
reSpeaker XVF3800 4-Mic Array:
  Input Channels: 2
  Manufacturer: Seeed Studio
  Output Channels: 2
  Current SampleRate: 16000
  Transport: USB
```

Read the firmware version with Seeed's Python host script (see [Checking and resetting the puck](#checking-and-resetting-the-puck-xvf_hostpy)):

```sh
uv run --no-project --python 3.15 --with pyusb --with libusb-package \
  python -I vendor/reSpeaker_XVF3800_USB_4MIC_ARRAY/python_control/xvf_host.py VERSION
```

```
VERSION: [2, 1, 1]
```

## Checking and resetting the puck: `xvf_host.py`

`puck.py` talks to the chip itself and puts it back the way it found it when it exits, except the ring, which it turns off: a dark ring means nothing is recording. You only need a separate tool when something is off, or to look under the hood. Seeed's `xvf_host.py` reads and writes any of the chip's settings over the same USB cable.

**When you need it**

- **Check the firmware version**, after flashing or before reporting a problem (`VERSION`).
- **The puck's button does nothing, or the ring stays red or blue, after `puck.py` crashed.** While recording, the app switches the button's built-in mute action off and drives mute and the LEDs itself. A crash can leave it that way. None of this is saved to the chip's flash, so **unplugging and replugging the puck also fixes it**. The commands below fix it without unplugging.
- **Mute or LEDs in a strange state** while experimenting.
- **Debugging:** read the direction of arrival, the mute line or the button while something misbehaves.
- **Saving or clearing settings** in the chip's flash. `puck.py` saves to flash only in `--setup`, and only the ring turned off, so the puck is dark after power-up. `CLEAR_CONFIGURATION 1` undoes it and brings back the factory direction ring.

**How to run it**

Get Seeed's repo once with `scripts/fetch_vendor.sh` (it lands in `vendor/`, outside git). Then, from the project folder:

```sh
alias xvf='uv run --no-project --python 3.15 --with pyusb --with libusb-package python -I vendor/reSpeaker_XVF3800_USB_4MIC_ARRAY/python_control/xvf_host.py'

xvf VERSION                          # firmware version, e.g. [2, 1, 1]
xvf -l                               # list every command
xvf MUTE_FUNCTION_ENABLE --values 1  # give the button its mute action back
xvf GPO_WRITE_VALUE --values 30 0    # unmute the mics
xvf LED_EFFECT --values 0            # ring off (the puck's idle look after --setup)
xvf DOA_VALUE                        # direction of arrival and speech flag
```

`uv run --no-project` builds a throwaway environment, so nothing is installed on the host, and `libusb-package` supplies libusb (no Homebrew libusb needed). Write values with `--values`, decimal or `0x` hex.

Seeed also ships a prebuilt binary, `host_control/mac_arm64/xvf_host`, but its command list is **older than firmware v2.1.1**: it reads `VERSION` but does not know `DOA_VALUE`, `LED_RING_COLOR`, `MUTE_FUNCTION_ENABLE` or LED mode 5. Use the Python script.

Commands this project uses:

| Command | Access | Meaning |
|---|---|---|
| `VERSION` | read | Firmware version, e.g. `[2, 1, 1]` |
| `DOA_VALUE` | read | `[angle 0 to 359, speech detected 0 or 1]` |
| `AEC_SPENERGY_VALUES` | read | Speech energy per beam. Above 0 means speech |
| `AEC_AZIMUTH_VALUES` | read | Beam directions in radians |
| `GPO_WRITE_VALUE 30 1` / `30 0` | write | Mute / unmute the mics at the chip (pin X0D30, also lights the red LED) |
| `GPO_READ_VALUES` | read | Output pins X0D11, X0D30, X0D31, X0D33, X0D39. Index 1 is the mute line |
| `GPI_READ_VALUES` | read | Input pins. Index 0 is the mute button (X1D09), 1 when released |
| `GPI_EVENT_PENDING_ALL` | read | Read and clear button press events |
| `MUTE_FUNCTION_ENABLE` | read/write | 1 = the button mutes by itself (default), 0 = the app handles it |
| `LED_EFFECT` | read/write | 0 off, 1 breath, 2 rainbow, 3 single color, 4 DoA (default), 5 ring |
| `LED_COLOR` | read/write | Color for single color mode, e.g. `0x00FF00` |
| `LED_DOA_COLOR` | read/write | Base color and direction color for DoA mode |
| `LED_RING_COLOR` | read/write | 12 colors, one per LED, for ring mode |
| `SAVE_CONFIGURATION 1` / `CLEAR_CONFIGURATION 1` | write | Save settings to flash / restore defaults |

To use a new command inside `puck.py`, copy its IDs from `xvf -l` into `COMMANDS` in `src/meeting_puck/xvf.py`.

## Running it

Everything Python lives in the project: `uv` creates `.venv/` from `pyproject.toml` and `uv.lock`. On the host you need only uv, Python 3.15 and (for flashing) dfu-util.

`./puck.py` is the entry point, like Django's `manage.py`. It hands itself to `uv run`, so it always uses the project's `.venv` (created and synced on first run). It works from any folder and keeps that folder as the current directory, so output lands where you run it.

```sh
./puck.py --setup             # once: write puck.toml, download the models (about 2.6 GB), make the puck dark when idle
./puck.py                     # start a session (muted: press space to begin)
./puck.py weekly meeting      # same, transcript named ..._weekly_meeting.md
./puck.py -ka board review    # also keep the audio
./puck.py -h                  # every option, key and : command
```

### Options

```
./puck.py [TITLE WORDS...] [options]
```

Every option has a `--long-form` and a short form made of its initials (`--keep-audio` / `-ka`). `./puck.py -h` shows the same list, plus the keys and `:` commands below.

| Short | Long | Default | Meaning |
|---|---|---|---|
| `-h` | `--help` | | Show every option, key and `:` command, with examples. |
| `-v` | `--version` | | Show the version (from `pyproject.toml`) and exit. Changes per version are in [CHANGELOG.md](CHANGELOG.md). |
| `-s` | `--setup` | | Write `puck.toml` if it is missing (see [Configuration](#configuration-pucktoml)), then download the models its backend needs into `models/` and exit: Silero VAD, TitaNet large, and Parakeet TDT 0.6B v3 for the chosen backend (MLX, about 2.5 GB, or ONNX int8, about 490 MB). Skips models already there and never overwrites `puck.toml`. If the puck is plugged in, it also saves a dark ring to the puck's flash, so the puck is dark whenever `puck.py` is not running (it still shows a short rainbow at power-up). It refuses if the puck looks mid-session (button mute off or mics muted). Without the puck it skips this step: run `--setup` again later. Needs the network; nothing else does. Use it on its own. |
| `-o DIR` | `--out DIR` | `recordings` | Folder for the transcript. |
| `-f PATH` | `--file PATH` | record live | Transcribe a recording instead of recording from the puck, then exit. Reads any format macOS can (m4a, wav, mp3, aiff), through the built-in `afconvert`. The same speech, speaker and name detection runs, with introductions on throughout and no direction data; once a speaker has a name from an introduction, later mentions of other names do not change it. The transcript is named after the file's start time (its modification time minus its length). Not with `--keep-audio` or `--max-seconds`. Ctrl-C stops and saves what is done. |
| `-ka` | `--keep-audio` | off | Also save the audio as a WAV with the same name as the transcript (16 kHz mono). |
| `-sp N` | `--speakers N` | no count | Expect N speakers. At most N, and room is kept for them after introductions end: someone who has not spoken yet still gets a slot (see the speaker list notes below). Change it mid-session with `:sp N`. |
| `-ms S` | `--max-seconds S` | run until stopped | Stop by itself after S seconds. For testing. |

**No puck?** Record with QuickTime (File > New Audio Recording) or Voice Memos, then run `./puck.py -f recording.m4a client call`. A laptop mic has none of the puck's beamforming or noise reduction, so expect a weaker transcript.

**Title words.** Anything that is not an option is the meeting title. `./puck.py weekly meeting` writes `recordings/20261130_1405_weekly_meeting.md`: the title is lowercased, anything other than letters and digits becomes `_`, and it is cut at 60 characters. Without a title the file is `recordings/20261130_1405.md`. A second session in the same minute gets `_2`. The title also goes into the frontmatter (`title:`) and the heading.

### Configuration (`puck.toml`)

Settings that you tune rather than pass each run live in `puck.toml` next to `puck.py`. `--setup` writes it once, with comments, and picks the thread count for this Mac. After that, edit it by hand; `--setup` never overwrites it. It is gitignored, since thread counts are per machine. Without the file every key takes its default. An unknown key or a bad value stops `./puck.py` with a message naming the file and key, so a typo never silently does nothing.

| Key | Default | Meaning |
|---|---|---|
| `transcribe.backend` | `"mlx"` | `"mlx"`: Parakeet on the Apple GPU through MLX (parakeet-mlx, bf16). `"onnx"`: Parakeet int8 through sherpa-onnx. Run `./puck.py --setup` after switching, to download that backend's model. |
| `onnx.threads` | performance cores minus 2 (6 on an M2 Max) | CPU threads for the ONNX backend. The two left over are for the voiceprints and the main loop. Ignored by MLX. |
| `onnx.provider` | `"cpu"` | ONNX execution provider: `"cpu"` or `"coreml"`. CoreML is experimental. Theory, not yet measured: the int8 model's quantized operations may not run under CoreML and fall back to the CPU, so it may not be faster. |
| `segments.max_seconds` | `20.0` | Longest speech segment, in seconds (2 to 120). A segment normally ends at a half-second pause; one that runs this long is cut. Shorter means lines appear sooner but more sentences are split. |
| `speakers.threads` | `4` | CPU threads for the TitaNet voiceprints. They run while Parakeet transcribes the same segment, so with the ONNX backend the two compete for the CPU: keep `onnx.threads` plus this near the number of performance cores (the ONNX defaults were measured with 6 + 2). With MLX the CPU is free for them. |

The transcript frontmatter (`model:`) records which backend ran, including the ONNX provider and threads.

### Keys and `:` commands while recording

| Key | Action |
|---|---|
| `space` | Mute / unmute. **A session starts muted**: press space to begin recording. |
| `i` | Introductions on / off (closes or reopens the speaker list, unless `:sp` leaves room) |
| `q` | Stop (Ctrl-C also stops) |
| `:` | Open the command line (vi style). Recording keeps going while you type. |

Command line: speaker commands all start with `s`. Type the command after `:`, then Enter to run it. Esc cancels, Backspace edits (Backspace on an empty line closes it). While the command line is open, every key is text, so space and `q` do not mute or stop.

| Command | Action |
|---|---|
| `:s<N> <name>` | Name speaker N, e.g. `:s2 Katie` or `:s2 Katie Smith`. Earlier lines are relabelled when the file closes, even if the speaker already had a name. A name set this way wins: introductions will not change it. For someone who has not spoken yet, it names the next new voice (it must be the next unused number, e.g. `:s2` when only Speaker 1 exists, and there must be room: introductions on, or `:sp` / `-sp` leaving a slot). |
| `:sm<A> <B>` | Merge speaker A into speaker B, e.g. `:sm3 1` when one person was split into two. A's earlier lines are relabelled as B when the file closes, and B's voiceprint learns from A's, so the split is less likely to happen again. Speaker numbers are never reused. |
| `:sls` | List the speakers with their numbers and last direction, and how many are expected if a count is set. |
| `:sp <N>` | Expect N speakers, e.g. `:sp 2`: the same setting as `-sp`, with the same name (also `:speakers`). Room is kept for them after introductions end. `:sp` alone shows the count and who is on the list; `:sp 0` removes the count. Setting it lower than the speakers there are only closes the list: nobody is removed. |
| `:note <text>` | Add a timestamped note to the transcript, e.g. `:note decision: ship Friday`. It appears in the transcript as `> [00:12:04] Note: decision: ship Friday` (a quote block) and in the terminal as `[00:12:04] Note: decision: ship Friday`. |
| `:q` | Stop recording (also `:quit`, `:wq`, `:x`). |
| `:h` | Show the commands (also `:help`). |

### Other scripts and settings

| Script | Meaning |
|---|---|
| `scripts/fetch_vendor.sh` | Clone or update Seeed's repo into `vendor/` (firmware images, `xvf_host.py`). |

| Environment variable | Default | Meaning |
|---|---|---|
| `PUCK_MODELS` | `<project>/models` | Where models are stored and read. |
| `PUCK_NAMES` | `<project>/names.txt` | The known-names list. |
| `PUCK_CONFIG` | `<project>/puck.toml` | The settings file (see [Configuration](#configuration-pucktoml)). |

From another folder, call it by path, or add an alias to `~/.zshrc`:

```sh
alias puck=~/Projects/jsayles/MeetingPuck/puck.py
```

`uv run puck ...` also works from inside the project.

Dev checks:

```sh
uv run ruff format . && uv run ruff check . && uv run pytest
```

`tests/test_cli.py` fails if an option, key or `:` command is missing from `-h` or from this README.

### Recording a meeting

`./puck.py` runs fully offline once `--setup` has downloaded the models.

- **Starts muted.** The ring breathes blue and nothing is recorded until you press space (or the puck's button). The transcript clock starts then, so the first line is near `00:00:00` however long you waited. If you stop without ever unmuting, no file is written.
- **Ring:** red while recording (red means recording), with a brighter red light pointing at whoever is talking. The red stays on when the room is quiet. Slow breathing blue while muted. Dark when `puck.py` is not running. The small red light in the middle is the chip's own mute light: it is on whenever the mics are cut.
- **Status line** (bottom of the terminal): `MUTED` (nothing recorded), `INTRO` (recording, introductions on) or `RECORD` (recording, introductions off), then the transcript time and what the puck hears. The columns never move.
- **Mute:** the space bar or the puck's mute button. Both use the chip's hardware mute, so the mics really go silent, and both stay in sync. While recording, the app owns the button. On exit it hands the button back to the firmware.
- **Introductions and the speaker list:** introductions are on when the session starts, and the status line says `INTRO` once you are recording. Each person says their name ("I'm Jacob", "my name is Jacob Sayles", or just "Jacob Sayles") and their label changes from `Speaker 1` to the name, including lines written before. A short "I'm Jacob" is enough: it names a new speaker, and that person's next longer remark fills in their voice. While introductions are on, a voice that matches nobody becomes a new speaker.
- **Press `i` when everyone has introduced themselves.** Without a count that closes the speaker list: no new speakers are guessed after that. A remark goes to the closest known voice if it is close enough, otherwise it is labelled `Speaker ?`, so a stranger's words (someone in the next room, a video) are never put in a real person's mouth. If someone joins late, press `i`, they introduce themselves, press `i` again.
- **Expect a number of speakers** with `-sp 2` or `:sp 2` when you know how many there will be. The list then stays open until there are that many, even with introductions off; names are only listened for while introductions are on. Name someone before they speak with `:s2 James`: their first line is labelled James. With introductions off a new speaker needs more evidence, so your own voice on an off day does not take the empty slot: a voice that matches nobody at all, or one that matches nobody well and comes from a direction no known speaker was last heard from. Several people on one video call share the laptop's direction, so they need the clearer voice difference. These thresholds are first guesses until a real multi-person recording. Lines spoken before someone gets a slot keep their old label. If a stray voice takes the slot, `:sm2 1` frees it again.
- **Fix a name by hand:** `:sls` shows the speaker numbers, `:s2 Katie` names Speaker 2. Use it when a name was misheard or someone did not introduce themselves. If one person was split into two speakers, `:sm3 1` merges them.
- **Spelling:** put known names in `names.txt` next to `puck.py`, one per line. A heard name close to a listed one takes the listed spelling (Parakeet hears "Jacob Sales", the transcript says "Jacob Sayles"); a first name alone also matches. `names.txt` stays out of git.
- **Distant voices:** speech from another room transcribes badly and matches nobody well. With the speaker list closed it shows as `Speaker ?`.
- **Stop:** `q` or Ctrl-C. The transcript is written line by line as you go, so even a crash keeps what was said.
- **Transcript:** each line has a timestamp and a speaker label such as `Speaker 1 (~45°)`. Speakers are told apart by voice (TitaNet voiceprints), so someone who moves keeps their label. The angle is the direction the voice came from. Very short remarks fall back to direction. `Speaker ?` means no confident match. Muted stretches show as `*[paused 3m 12s]*`. The terminal shows the same lines as plain text, without the Markdown bold, italics or `>`.
- **Frontmatter:** `title` (if given), `date` in local time with its UTC offset (`2026-11-30T14:05-08:00`), `timezone` (`America/Los_Angeles`), `duration`, `puck_version` (the Meeting Puck version that wrote it, as `./puck.py --version` shows), `model`, `device` and `speakers`.

How it works: the XVF3800 does the audio processing and direction finding. Silero VAD decides where speech starts and stops (a guided test showed the chip's own speech signals also fire on typing and tapping). Parakeet TDT 0.6B v3 transcribes each segment, by default on the Apple GPU through MLX; the ONNX backend runs the int8 model on the CPU instead (MLX about 90 times faster than real time on an M2 Max, ONNX about 40 times with 6 threads). NeMo TitaNet large computes a voiceprint per segment to tell speakers apart, on its own thread while Parakeet transcribes the same segment.

### Microphone permission

macOS gives an app silence (all zeros, no error) until it has microphone permission. The first run from a new terminal app should ask. If you unmute and talk but nothing is ever transcribed, open **System Settings > Privacy & Security > Microphone**, turn on the terminal app you run it from (Terminal, iTerm, Visual Studio Code), then quit and reopen that app.

## Troubleshooting

- **You talk but nothing is transcribed.** Microphone permission, see above. Also check the session is unmuted (red ring, not breathing blue).
- **The button does nothing or the ring stays red or blue after a crash.** Unplug and replug the puck, or see [Checking and resetting the puck](#checking-and-resetting-the-puck-xvf_hostpy).
- **Nothing shows up on the Mac.** Check you are in the port next to the headphone jack. If you are, the puck is probably on I2S firmware: flash it (above).
- **An Espressif device shows up.** You are in the XIAO port. Swap to the other one.
- **Still nothing, in either port.** Try a cable you know carries data (some USB-C cables only charge), plugged straight into the Mac rather than a hub.
- **`dfu-util -l` finds nothing.** The puck is not in Safe Mode. Redo step 2 and wait for the blinking red light.
