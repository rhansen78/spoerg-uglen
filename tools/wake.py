#!/usr/bin/env python3
"""The wake word, built ourselves: a small model trained on the family's own voices.

It learns what "Hej Ugle" sounds like, not how it is spelled. (Matching on a
local transcript was tried first, 2027-01-02, and failed: 4 of 13 real
utterances with Parakeet, 0 to 1 of 13 with Whisper.)

    .venv/bin/python tools/wake.py record NAME   # one long recording into recordings/
    .venv/bin/python tools/wake.py train         # train on recordings/, save models/hej-ugle.npz
    .venv/bin/python tools/wake.py test          # score the held-out recordings (test-*)
    .venv/bin/python tools/wake.py listen        # the owl, listening for "Hej Ugle"

Until there are no- recordings of the family, `train` also uses the generated
clips in audio/ as other sound. That is a stopgap, and it wakes too easily.

Recording names decide how a file is used:

    yes-...        "Hej Ugle" said many times, a pause between      -> training
    no-...         anything else: talk, near-misses, household sound -> training
    test-yes-...   "Hej Ugle" from another spot in the room          -> held out
    test-no-...    other sound the model has never heard             -> held out

How it works: sound goes through two small open models from openWakeWord (a
mel spectrogram and Google's speech embedding), which turn the last 1.5 s into
numbers that describe the sound. A tiny classifier trained here decides whether
those numbers are "Hej Ugle". Everything runs on the device; the recordings and
the trained model hold the family's voices and are never committed.

Needs: pip install -r requirements.txt, and in models/ the files
melspectrogram.onnx and embedding_model.onnx (openWakeWord v0.5.1 release) and
silero_vad_v5.onnx (sherpa-onnx asr-models release).
"""

import argparse
import queue
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np
import onnxruntime
import sherpa_onnx

import owl

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
MODEL = MODELS / "hej-ugle.npz"
RECORDINGS = ROOT / "recordings"  # not committed
RATE = 16000
WINDOW = 24000        # 1.5 s: what the classifier looks at
HOP = 2560            # 0.16 s: how often it looks
FOLLOW_UP = 8.0       # seconds after the owl has spoken in which an answer needs no wake word
LONGEST = 10.0        # seconds: the longest thing the owl listens to in one go
REFRACTORY = 2.0      # seconds after a wake in which it cannot wake again
COPIES = 20           # varied copies made of each training utterance


# --- sound in -----------------------------------------------------------------

def load(path):
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768


def speech_detector():
    config = sherpa_onnx.VadModelConfig()
    config.silero_vad.model = str(MODELS / "silero_vad_v5.onnx")
    config.silero_vad.min_speech_duration = 0.25
    config.silero_vad.min_silence_duration = 0.5
    config.sample_rate = RATE
    return sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=120), config.silero_vad.window_size


def utterances(samples):
    """Where someone speaks: a list of (start, end) in samples."""
    detector, window = speech_detector()
    found = []

    def collect():
        while not detector.empty():
            found.append((detector.front.start, detector.front.start + len(detector.front.samples)))
            detector.pop()

    for start in range(0, len(samples) - window + 1, window):
        detector.accept_waveform(samples[start:start + window])
        collect()
    detector.flush()
    collect()
    return found


# --- sound to numbers ---------------------------------------------------------

class Features:
    """Turns 1.5 s of sound into the numbers the classifier looks at."""

    def __init__(self):
        for name in ("melspectrogram.onnx", "embedding_model.onnx", "silero_vad_v5.onnx"):
            if not (MODELS / name).exists():
                sys.exit(f"Missing models/{name}. See the top of tools/wake.py.")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1
        self.mel = onnxruntime.InferenceSession(str(MODELS / "melspectrogram.onnx"), options, providers=["CPUExecutionProvider"])
        self.embedding = onnxruntime.InferenceSession(str(MODELS / "embedding_model.onnx"), options, providers=["CPUExecutionProvider"])

    def __call__(self, window):
        """`window`: exactly WINDOW samples between -1 and 1."""
        sound = (window * 32767).astype(np.float32)[None]  # the mel model expects 16-bit scale
        mel = np.squeeze(self.mel.run(None, {"input": sound})[0]) / 10 + 2
        frames = np.array([mel[i:i + 76] for i in range(0, mel.shape[0] - 75, 8)], dtype=np.float32)[..., None]
        return np.squeeze(self.embedding.run(None, {"input_1": frames})[0]).reshape(-1)


def window_ending_at(samples, end):
    """The WINDOW samples that end at `end`, with quiet noise in front if the recording is too short."""
    end = min(end, len(samples))
    piece = samples[max(0, end - WINDOW):end]
    if len(piece) < WINDOW:
        quiet = np.random.default_rng(0).normal(0, 0.001, WINDOW - len(piece)).astype(np.float32)
        piece = np.concatenate([quiet, piece])
    return piece


def padded(samples):
    """A recording with quiet before and after, so that its first and last words are looked at like any others."""
    rng = np.random.default_rng(0)
    quiet = lambda n: rng.normal(0, 0.001, n).astype(np.float32)
    return np.concatenate([quiet(WINDOW), samples, quiet(RATE // 2)])


# --- the classifier -----------------------------------------------------------

def fit(x, y, epochs=400, l2=0.1):
    """Logistic regression with numpy. Returns what `score` needs."""
    mean, spread = x.mean(0), x.std(0) + 1e-6
    x = (x - mean) / spread
    weight_of = np.where(y == 1, 0.5 / max(y.sum(), 1), 0.5 / max((1 - y).sum(), 1))  # both classes count the same
    w, b = np.zeros(x.shape[1]), 0.0
    m, v, mb, vb = np.zeros_like(w), np.zeros_like(w), 0.0, 0.0
    for step in range(1, epochs + 1):  # Adam
        p = 1 / (1 + np.exp(-(x @ w + b)))
        error = (p - y) * weight_of
        gw, gb = x.T @ error + l2 * w, error.sum()
        m, v = 0.9 * m + 0.1 * gw, 0.999 * v + 0.001 * gw ** 2
        mb, vb = 0.9 * mb + 0.1 * gb, 0.999 * vb + 0.001 * gb ** 2
        w -= 0.05 * (m / (1 - 0.9 ** step)) / (np.sqrt(v / (1 - 0.999 ** step)) + 1e-8)
        b -= 0.05 * (mb / (1 - 0.9 ** step)) / (np.sqrt(vb / (1 - 0.999 ** step)) + 1e-8)
    return {"w": w, "b": b, "mean": mean, "spread": spread}


def score(model, features):
    z = ((features - model["mean"]) / model["spread"]) @ model["w"] + model["b"]
    return 1 / (1 + np.exp(-z))


def wakes(model, features, samples, threshold):
    """Run over a recording as the owl would, live. Returns (time in samples, score) for each wake."""
    found, blocked_until = [], 0
    samples = padded(samples)
    for end in range(WINDOW + HOP, len(samples) + 1, HOP):
        if end < blocked_until:
            continue
        value = score(model, features(samples[end - WINDOW:end]))
        if value >= threshold:
            found.append((end - WINDOW, float(value)))  # time in the unpadded recording
            blocked_until = end + int(REFRACTORY * RATE)
    return found


# --- training data ------------------------------------------------------------

def varied(rng, samples, end, noise):
    """One training copy of an utterance: shifted a little, louder or softer, with room noise."""
    shift = int(rng.uniform(0.05, 0.35) * RATE)
    piece = window_ending_at(samples, end + shift) * rng.uniform(0.3, 1.5)
    if noise is not None and len(noise) > WINDOW and rng.random() < 0.7:
        start = rng.integers(0, len(noise) - WINDOW)
        piece = piece + noise[start:start + WINDOW] * rng.uniform(0.05, 0.3)  # in the background, not on top
    return np.clip(piece, -1, 1)


def examples(features, yes_files, no_sound, seed=0):
    """Feature rows and labels. Positives are varied copies of each utterance in the yes files;
    negatives are every other HOP of the other sound (a list of sample arrays)."""
    rng = np.random.default_rng(seed)
    noise = np.concatenate(no_sound) if no_sound else None
    rows, labels = [], []
    for name in yes_files:
        samples = load(name)
        for _, end in utterances(samples):
            for _ in range(COPIES):
                rows.append(features(varied(rng, samples, end, noise)))
                labels.append(1)
    for samples in no_sound:
        samples = padded(samples)
        for end in range(WINDOW + HOP, len(samples) + 1, HOP * 2):
            rows.append(features(samples[end - WINDOW:end]))
            labels.append(0)
    return np.array(rows), np.array(labels, dtype=float)


def report(model, features, yes_files, no_files, threshold):
    """Misses and false wakes, counted the way the owl would experience them."""
    caught = total = false = 0
    seconds = 0.0
    for name in yes_files:
        samples = load(name)
        spoken = utterances(samples)
        hits = wakes(model, features, samples, threshold)
        ok = sum(any(start <= at <= end + RATE for at, _ in hits) for start, end in spoken)
        extra = sum(not any(start <= at <= end + RATE for start, end in spoken) for at, _ in hits)
        caught, total, false = caught + ok, total + len(spoken), false + extra
        print(f"  {Path(name).name:28} woke on {ok} of {len(spoken)}" + (f", plus {extra} wake(s) outside the phrase" if extra else ""))
    for name in no_files:
        samples = load(name)
        hits = wakes(model, features, samples, threshold)
        false, seconds = false + len(hits), seconds + len(samples) / RATE
        if hits:
            print(f"  {Path(name).name:28} FALSE WAKE at " + ", ".join(f"{at / RATE:.0f} s" for at, _ in hits))
    started = time.monotonic()
    features(np.zeros(WINDOW, dtype=np.float32))
    took = time.monotonic() - started
    print(f"\nShould wake: {caught} of {total} caught, {total - caught} missed.")
    print(f"False wakes: {false} in {seconds / 60:.1f} minutes of other sound.")
    print(f"One check takes {took * 1000:.0f} ms on this machine, and runs every {HOP / RATE:.2f} s.")
    return caught, total, false


def choose_threshold(model, features, no_sound):
    """Just above the highest score any of this other sound got, kept between 0.9 and 0.97."""
    highest = 0.0
    for samples in no_sound:
        samples = padded(samples)
        for end in range(WINDOW + HOP, len(samples) + 1, HOP):
            highest = max(highest, float(score(model, features(samples[end - WINDOW:end]))))
    return float(min(max(0.9, highest + 0.02), 0.97))


# --- commands -----------------------------------------------------------------

def recordings(prefix):
    return sorted(str(p) for p in RECORDINGS.glob(f"{prefix}*.wav"))


def cmd_record(args):
    RECORDINGS.mkdir(exist_ok=True)
    number = len(list(RECORDINGS.glob(f"{args.name}-*.wav"))) + 1
    target = RECORDINGS / f"{args.name}-{number:02d}.wav"
    print("One long recording. For a yes- file: say \"Hej Ugle\" many times, with a pause of a second or two between.")
    try:
        owl.record(target)
    except (KeyboardInterrupt, EOFError):
        return
    samples = load(target)
    print(f"Saved recordings/{target.name}: {len(samples) / RATE:.0f} s, {len(utterances(samples))} utterance(s) found.")


def cmd_train(_):
    yes, no = recordings("yes-"), recordings("no-")
    generated = sorted(str(p) for p in (ROOT / "audio").glob("voice-test/*/eleven_v4_turbo/*.mp3")) \
        + sorted(str(p) for p in (ROOT / "audio").glob("wake-test/synthetic/no-*.mp3"))
    if not yes or not (no or generated):
        sys.exit("Need at least one yes-*.wav and one no-*.wav in recordings/. See: tools/wake.py record -h")
    if not no:
        print("No no- recordings yet: using only generated voices as other sound. Expect false wakes on real talk.")
    features = Features()
    other = [load(name) for name in no + generated]
    # The last fifth of each piece of other sound is kept out of training and used only to set the threshold.
    learn = [samples[:len(samples) * 4 // 5] for samples in other]
    held = [samples[len(samples) * 4 // 5:] for samples in other]
    x, y = examples(features, yes, learn)
    print(f"Training on {int(y.sum())} varied copies of \"Hej Ugle\" and {int((1 - y).sum())} pieces of other sound.")
    model = fit(x, y)
    threshold = choose_threshold(model, features, held)
    np.savez(MODEL, threshold=threshold, **model)
    print(f"Saved models/{MODEL.name} (threshold {threshold:.2f}).")
    print("The score that counts is on the test- recordings: tools/wake.py test")


def saved_model():
    if not MODEL.exists():
        sys.exit("No trained model yet. Run: tools/wake.py train")
    saved = np.load(MODEL)
    return {key: saved[key] for key in ("w", "b", "mean", "spread")}, float(saved["threshold"])


def cmd_test(_):
    yes, no = recordings("test-yes-"), recordings("test-no-")
    if not yes and not no:
        sys.exit("No test-yes-*.wav or test-no-*.wav in recordings/.")
    model, threshold = saved_model()
    report(model, Features(), yes, no, threshold)


# --- listen -------------------------------------------------------------------

class Microphone:
    """The microphone as a stream of 0.1 s pieces. `source` is a file, for testing without one."""

    def __init__(self, source=None):
        where = ["-i", str(source)] if source else ["-f", "avfoundation", "-i", owl.MIC]
        self.pieces = queue.Queue()
        self.capture = subprocess.Popen(["ffmpeg", "-loglevel", "error", *where, "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"],
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)  # hides the macOS camera warnings
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while data := self.capture.stdout.read(3200):
            self.pieces.put(np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768)
        self.pieces.put(None)

    def next(self):
        """The next 0.1 s, or None when the sound has ended."""
        piece = self.pieces.get()
        if piece is None:
            self.pieces.put(None)  # the end stays the end, however often it is asked for
        return piece

    def forget(self):
        """Drop what was heard while the owl itself was speaking."""
        while not self.pieces.empty():
            if self.next() is None:
                return


def rest_of_speech(mic, before, wait):
    """Keep listening until the speaker stops. `before` is sound already heard.
    Returns None if nobody starts speaking within `wait` seconds."""
    detector, window = speech_detector()
    heard, pending, spoke, since = [before], np.zeros(0, dtype=np.float32), False, 0.0
    while since < LONGEST and (piece := mic.next()) is not None:
        heard.append(piece)
        since += len(piece) / RATE
        pending = np.concatenate([pending, piece])
        while len(pending) >= window:
            detector.accept_waveform(pending[:window])
            pending = pending[window:]
        if detector.is_speech_detected():
            spoke = True
        elif spoke or since >= wait:
            break
    return np.concatenate(heard) if spoke or len(before) else None


def answer(samples, history):
    with tempfile.TemporaryDirectory() as folder:
        clip = Path(folder) / "child.wav"  # deleted as soon as the owl has answered
        with wave.open(str(clip), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(RATE)
            out.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())
        owl.turn(clip, history)


def cmd_listen(args):
    model, threshold = saved_model()
    features = Features()
    owl.load_env()
    owl.LESSON = args.lesson
    mic = Microphone(args.file)
    history, recent = [], np.zeros(WINDOW, dtype=np.float32)
    print('Listening. Say "Hej Ugle". Ctrl+C to stop.')
    try:
        while (piece := mic.next()) is not None:
            recent = np.concatenate([recent, piece])[-WINDOW:]
            value = float(score(model, features(recent)))
            if value < threshold:
                continue  # not for the owl: forgotten here, never sent anywhere
            print(f"  [woke, score {value:.2f}]", file=sys.stderr)
            samples = rest_of_speech(mic, recent, wait=0.5)
            while samples is not None:
                answer(samples, history)
                mic.forget()
                samples = rest_of_speech(mic, np.zeros(0, dtype=np.float32), wait=FOLLOW_UP)
            recent = np.zeros(WINDOW, dtype=np.float32)
    except KeyboardInterrupt:
        print("\nFarvel!")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser("record", help="one long recording; Enter starts it, Enter stops it")
    record.add_argument("name", help="yes-dad, no-talk, test-yes-son, test-no-house ... (see the top of this file)")
    record.set_defaults(run=cmd_record)
    commands.add_parser("train", help="train on yes-* and no-* recordings").set_defaults(run=cmd_train)
    commands.add_parser("test", help="score the held-out test-* recordings").set_defaults(run=cmd_test)
    listen = commands.add_parser("listen", help='the owl, listening for "Hej Ugle"')
    listen.add_argument("--file", help="listen to a sound file instead of the microphone (for testing)")
    listen.add_argument("--lesson", help="a lesson file, e.g. lessons/01-a-i-u.txt")
    listen.set_defaults(run=cmd_listen)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
