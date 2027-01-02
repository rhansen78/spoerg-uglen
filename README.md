# 🦉 Spørg Uglen — a Danish-first AI learning owl

> *"Ask the Owl."* A Raspberry Pi–powered voice companion that helps me teach my 5-year-old the Danish alphabet — with glowing eyes, a warm personality, and a brain that actually listens.

![Spørg Uglen enclosure concept: an octagonal base with a clear dome and two glowing eye rings](docs/images/enclosure-concept.svg)

<!-- TODO: replace the concept drawing with a GIF once the owl works. A 5-second clip of the eyes lighting up and the owl answering does more than any paragraph. -->
<!-- ![Spørg Uglen in action](docs/images/demo.gif) -->

Most AI tutors for kids speak English. Spørg Uglen is **Danish-first** by design — the voice, the letter sounds, the phonics, and the personality are all built for a Danish child. It's a build-in-public project: I'm learning hardware, audio, and on-device AI as I go, and documenting the whole thing.

---

## What it is

A clear acrylic dome on a laser-cut base. Inside: a Raspberry Pi 5, a far-field microphone array, a speaker, and two glowing NeoPixel rings for eyes. A child says *"Hej Ugle"*, asks a question, and the owl answers in a friendly Danish voice.

- 🗣️ **Voice-first** — far-field mic array, wake word, natural conversation
- 🇩🇰 **Danish-first** — localized voice, letter sounds, and teaching style
- 👀 **Expressive eyes** — the rings show listening / thinking / celebrating, and (hardware permitting) turn toward whoever's speaking
- 🧠 **Remembers** — tracks which letters are mastered, interests, and progress over time, stored **locally**
- 🔄 **Swappable personas** — config files switch the owl between tutor, storyteller, and more
- 📱 **Phone control** — a local web app to switch personas, track API cost, and manage WiFi

---

## How it works

```
"Hej Ugle"  →  wake word (local)
                    ↓
              speech-to-text  ──────────────┐
                    ↓                        │  (cloud, or local Whisper)
              Claude Haiku  (the brain) *    │
                    ↓                        │
              ElevenLabs v4 Turbo  (TTS) ────┘
                    ↓
              speaker  +  eye animation

* harder questions are handed to a larger Claude model
```

- **Brain:** Claude Haiku for the scripted lessons — fast, cheap, good at staying in character. When a question is harder than the script, the owl switches to a larger Claude model.
- **Voice:** ElevenLabs **v4 Turbo** (~100 ms, 90+ languages incl. Danish), pay-as-you-go (~$3/mo at this usage).
- **Phrase cache:** fixed lines (greetings, the 29 Danish letter names, an "A som i abe" line for each, standard praise) are synthesized once and replayed from the SD card — instant and free.
- **Memory:** a local SQLite store, never leaves the device.

---

## Why these choices

The obvious alternative is a fully local, open-source stack such as Hugging Face's [speech-to-speech](https://github.com/huggingface/speech-to-speech), which runs speech recognition, the language model and the voice on your own machine. I read through it before settling the design, and went another way for three reasons:

- **The hardware is small.** Their default pipeline plans for 16 GB of unified memory or 24 GB of VRAM. The owl is a fanless Raspberry Pi 5 with 4 GB, running on battery.
- **The voice has to be Danish.** Their default voice model lists ten languages, and Danish is not one of them. The owl teaches letter sounds, so the voice matters most. ElevenLabs lists Danish, and a first test by ear (see [`tools/voice_test.py`](tools/voice_test.py)) went well for sentences and for lines like "A som i abe". A letter spoken on its own came out badly, so the owl's letter names are cut from the end of a full sentence.
- **It should stay quiet until asked.** Their pipeline listens continuously and I found no wake word in it. In a home with a 5-year-old, the owl waits for *"Hej Ugle"*.

**The trade-off:** with a local stack, audio never leaves the machine. Here, what is said after the wake word goes to cloud services for transcription, the answer and the voice. The wake word, the cached phrases and the owl's memory stay on the device. ElevenLabs keeps a log of requests by default, and turning that off is an enterprise feature. If an open model with good Danish speech that fits on a Pi appears, this is the first choice to revisit.

**Borrowed from it:** wait out a child's mid-sentence pauses before answering, don't treat a cough as an interruption, test echo cancellation early, keep transcripts out of the logs, time each stage separately, and keep the stages swappable.

---

## Bill of materials

| Part | What it's for | Notes |
|------|---------------|-------|
| Raspberry Pi 5 (4 GB) | The brain host | |
| Geekworm X1200 UPS HAT | Power + battery backup | Mounts under the Pi; onboard power button + safe shutdown |
| 2× Samsung INR18650-35E (3450 mAh) | Battery cells | Flat-top, unprotected, **new** (no reclaimed cells) |
| Official Raspberry Pi 27W USB-C PSU | Mains power | 5.1 V / 5 A, EU plug |
| The Pi Hut low-profile passive heatsink | Silent cooling | Fanless — STT runs in the cloud |
| ReSpeaker XVF3800 USB 4-Mic Array | Far-field listening + audio out | **No-XIAO** variant (factory USB firmware, plug-and-play) |
| Seeed Mono Enclosed Speaker, 4 Ω 5 W | The voice | 50 × 45 × 22 mm |
| 2× Adafruit NeoPixel Ring 16 (ADA-1463) | Glowing eyes | 44.5 mm OD each |
| SanDisk Extreme 64 GB microSD | OS + cache + memory | |
| USB microSD card reader | Flashing the card | |
| Dupont M/F jumper wires | Wiring | |
| 74AHCT125 level shifter | Eye data signal, 3.3 V to 5 V | With a small breadboard or perfboard to hold it |
| Resistor, 300–500 Ω | Eye data line | At the ring end of the wire |
| Capacitor, 500–1000 µF, 6.3 V or higher | Across the eyes' power | |
| Soldering iron, solder, thin wire | The eye rings have solder pads | |
| M2.5 standoffs and screws | Hold the X1200 under the Pi | Check the X1200's bag first; it lists only four screws |
| Clear 130 mm acrylic dome, flanged, 4 holes | The "face" | Eyes glow through it |
| Laser-cut 3 mm acrylic base (octagon) | Enclosure | DXF follows once the sizes are final |

---

## Wiring

> Pin assignments are confirmed at assembly — this is the working plan.

| From | To | Notes |
|------|----|-------|
| 27 W USB-C PSU | X1200 UPS HAT (USB-C in) | Powers the stack; UPS charges the cells. Never into the Pi's own USB-C |
| X1200 UPS HAT | Pi 5 underside (spring pins) | HAT feeds the Pi, no cable; power button + auto power-cut on shutdown. Uses GPIO2, 3, 6 and 16 |
| 2× 18650 cells | X1200 battery holder | Flat-top, unprotected |
| ReSpeaker XVF3800 | Pi USB-A | Plug-and-play |
| Mono speaker (4 Ω 5 W) | XVF3800 speaker output | Behind the front speaker grille |
| 2× NeoPixel Ring 16 | Pi GPIO18 (data) through a 74AHCT125, 5 V, GND | Chain DOUT→DIN. Not yet confirmed on a Pi 5; see the checklist |
| microSD | Pi microSD slot | |

A wiring diagram follows at assembly. The step-by-step order, with a test after each part, is in the [assembly checklist](docs/assembly-checklist.md).

---

## Build log

I'm building this in public. Milestones live in [`docs/build-log/`](docs/build-log/), newest first, and each one gets a GitHub **Release**:

- `2026-12-31` — [First light: the plan, the parts, the enclosure design](docs/build-log/2026-12-31-first-light.md)
- *(next)* — Assembly + first measurements
- *(next)* — Eyes light up
- *(next)* — First Danish word recognised

Follow along via [Releases](https://github.com/rhansen78/spoerg-uglen/releases) (**Watch → Custom → Releases** gets you an email for each one), or ⭐ the repo to keep it on your radar.

---

## A note on privacy

This is built for a real child, who is kept **pseudonymous** here. No face photos, no voice recordings, and none of the kid's saved data are published — only the owl, the tech, and the journey. If you build your own, please do the same for yours.

---

## License

- **Code** — [MIT](LICENSE)
- **Hardware & documentation** — [CC BY-SA 4.0](LICENSE-hardware) (attribution, share-alike)

Build one, remix it, teach your own kid their letters. If you do, I'd love to see it.

---

## Credits

Built by [@rhansen78](https://github.com/rhansen78) in Copenhagen 🇩🇰, learning in public.
Powered by [Claude](https://claude.ai), [ElevenLabs](https://elevenlabs.io), and the Raspberry Pi + Adafruit + Seeed ecosystems.
