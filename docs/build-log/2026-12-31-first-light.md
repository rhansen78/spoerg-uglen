# First light: the plan, the parts, the enclosure design

*31 December 2026*

This is the starting point. Nothing is assembled yet. What exists today is a plan, a parts list and a concept for the enclosure, and this log is where the rest gets written down as it happens.

## The plan

Spørg Uglen ("Ask the Owl") is a voice companion that helps me teach my 5-year-old the Danish alphabet. A child says *"Hej Ugle"*, asks a question, and the owl answers in Danish while its eyes show what it is doing.

The pipeline is: a local wake word, speech-to-text, Claude as the brain, ElevenLabs for the Danish voice, then the speaker and the eye animation. Claude Haiku handles the scripted lessons, and the owl switches to a larger Claude model when a question is harder than the script. Fixed lines such as greetings and the letter sounds are synthesized once and replayed from the SD card. What the owl remembers about progress is stored locally on the device.

## The parts

The full bill of materials is in the [README](../../README.md#bill-of-materials). The short version:

- Raspberry Pi 5 (4 GB) on a Geekworm X1200 UPS HAT with two 18650 cells
- ReSpeaker XVF3800 USB 4-mic array for far-field listening and audio out
- A 4 Ω 5 W enclosed mono speaker
- Two Adafruit NeoPixel Ring 16 for the eyes
- A clear 130 mm flanged acrylic dome and a laser-cut 3 mm acrylic base

## The enclosure concept

An octagonal base holds the electronics and the speaker. A clear dome sits on top as the face, with the two eye rings glowing through it.

![Enclosure concept: front and top view](../images/enclosure-concept.svg)

The drawing is to scale for the sizes that are fixed by the parts: the 130 mm dome, the 44.5 mm eye rings, the 50 × 45 × 22 mm speaker and the 3 mm panels. The base width, the base height and the flange width are illustrative. They get measured and decided at assembly, and the DXF for the laser cutter follows once they are final.

## What is next

1. Assembly and first measurements, which settle the open sizes above
2. Eyes light up
3. First Danish word recognised

## Following along

Each milestone gets a GitHub Release. To get an email for each one, use **Watch → Custom → Releases** on the repository.
