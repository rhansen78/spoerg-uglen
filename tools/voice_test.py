#!/usr/bin/env python3
"""Voice test: does an ElevenLabs voice say the Danish letters well enough?

Generates the lines in voice_test_phrases.txt as mp3 files, one folder per
voice and model, so they can be compared by ear. Standard library only.

    python3 tools/voice_test.py models              # models that list Danish
    python3 tools/voice_test.py voices              # voices on the account
    python3 tools/voice_test.py plan                # what would be sent, no API call
    python3 tools/voice_test.py generate            # the owl's voice
    python3 tools/voice_test.py generate --voice VOICE_ID [--voice ...]

The API key is read from ELEVENLABS_API_KEY, or from a .env file in the
repository root (see .env.example). Output goes to audio/voice-test/,
which is not committed.
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PHRASES = Path(__file__).resolve().parent / "voice_test_phrases.txt"
OUT = ROOT / "audio" / "voice-test"
API = "https://api.elevenlabs.io"
# The owl's voice, chosen by ear on 2027-01-02: "Mathias - Engaging, Natural and Warm".
DEFAULT_VOICE = "ygiXC2Oa1BiHksD3WkJZ"
DEFAULT_MODELS = ["eleven_v4_turbo"]  # chosen over eleven_v4 on 2027-01-02
LANGUAGE = "da"
SEED = 1
CUT_LEAD = 0.04  # seconds kept before a cut-out part, so its first sound is not clipped


def api_key():
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip().removeprefix("export ").strip() == "ELEVENLABS_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        sys.exit("No API key. Set ELEVENLABS_API_KEY, or copy .env.example to .env and fill it in.")
    return key


def call(method, path, body=None):
    """One API request. Returns the response bytes; exits with the error body on failure."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(API + path, data=data, method=method)
    request.add_header("xi-api-key", api_key())
    if data:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:1000]
        sys.exit(f"{method} {path} failed with HTTP {error.code}:\n{detail}")
    except urllib.error.URLError as error:
        sys.exit(f"{method} {path} failed: {error.reason}")


def read_phrases(sets=None):
    """Lines look like 'set/id | text'. Returns a list of (set, id, text)."""
    phrases = []
    for number, line in enumerate(PHRASES.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, text = line.partition("|")
        group, slash, name = key.strip().partition("/")
        if not separator or not slash or not text.strip():
            sys.exit(f"{PHRASES.name} line {number}: expected 'set/id | text', got: {line}")
        if sets is None or group in sets:
            phrases.append((group, name.strip(), text.strip()))
    return phrases


def cut_out(voice, body, index, target):
    """Speak the whole line, keep the audio from character `index` to the end.

    A letter on its own is pronounced badly; the same letter at the end of a
    sentence is pronounced well. So the sentence is generated with character
    timings and everything before the marked part is cut away with ffmpeg.
    """
    if not shutil.which("ffmpeg"):
        sys.exit("Lines with [brackets] need ffmpeg to cut the audio. Install it: brew install ffmpeg")
    reply = json.loads(call("POST", f"/v1/text-to-speech/{voice}/with-timestamps", body))
    start = max(0.0, reply["alignment"]["character_start_times_seconds"][index] - CUT_LEAD)
    whole = target.with_suffix(".whole.mp3")
    whole.write_bytes(base64.b64decode(reply["audio_base64"]))
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", str(whole), str(target)], check=True)
    finally:
        whole.unlink()


def cmd_models(_):
    for model in json.loads(call("GET", "/v1/models")):
        if not model.get("can_do_text_to_speech"):
            continue
        languages = [language.get("language_id") for language in model.get("languages") or []]
        danish = "Danish: yes" if LANGUAGE in languages else "Danish: NOT LISTED"
        print(f"{model['model_id']:28} {danish:20} {model.get('name', '')}")


def cmd_voices(args):
    query = {"page_size": 100}
    if args.search:
        query["search"] = args.search
    token, count = None, 0
    while True:
        if token:
            query["next_page_token"] = token
        page = json.loads(call("GET", "/v2/voices?" + urllib.parse.urlencode(query)))
        for voice in page.get("voices", []):
            verified = voice.get("verified_languages") or []
            danish = sorted({v.get("model_id", "?") for v in verified if v.get("language") == LANGUAGE})
            if args.danish and not danish:
                continue
            count += 1
            labels = ", ".join(f"{k}={v}" for k, v in (voice.get("labels") or {}).items())
            print(f"{voice['voice_id']}  {voice.get('name', '')}  [{voice.get('category', '')}]")
            print(f"    labels: {labels or '-'}")
            print(f"    verified for Danish on: {', '.join(danish) or 'none listed'}")
        token = page.get("next_page_token")
        if not page.get("has_more") or not token:
            break
    print(f"\n{count} voice(s) shown.")
    if args.danish and not count:
        print("No voice on this account is verified for Danish. That is a finding in itself:")
        print("add a Danish voice from the ElevenLabs voice library, then run this again.")


def cmd_plan(args):
    phrases = read_phrases(args.sets)
    characters = sum(len(text) for _, _, text in phrases)
    for group, name, text in phrases:
        print(f"{group + '/' + name:16} {text}")
    print(f"\n{len(phrases)} lines, {characters} characters per voice and model.")
    print(f"Models: {', '.join(args.model or DEFAULT_MODELS)}. Nothing was sent.")


def cmd_generate(args):
    phrases = read_phrases(args.sets)
    models = args.model or DEFAULT_MODELS
    args.voice = args.voice or [DEFAULT_VOICE]
    characters = sum(len(text) for _, _, text in phrases)
    runs = len(args.voice) * len(models)
    print(f"{len(phrases)} lines x {runs} voice/model combination(s): up to {characters * runs} characters.")
    made = skipped = 0
    for voice in args.voice:
        for model in models:
            folder = OUT / voice / model
            folder.mkdir(parents=True, exist_ok=True)
            for group, name, text in phrases:
                target = folder / f"{group}-{name}.mp3"
                if target.exists() and not args.force:
                    skipped += 1
                    continue
                spoken = text.replace("[", "").replace("]", "")
                body = {"text": spoken, "model_id": model, "language_code": LANGUAGE, "seed": SEED}
                if "[" in text:
                    cut_out(voice, body, text.index("["), target)
                else:
                    target.write_bytes(call("POST", f"/v1/text-to-speech/{voice}", body))
                made += 1
                print(f"  {target.relative_to(ROOT)}")
    print(f"\nDone: {made} generated, {skipped} already there. Listen in: {OUT.relative_to(ROOT)}/")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("models", help="list text-to-speech models and whether they list Danish").set_defaults(run=cmd_models)

    voices = commands.add_parser("voices", help="list the voices on the account")
    voices.add_argument("--danish", action="store_true", help="only voices verified for Danish")
    voices.add_argument("--search", help="search in name, description and labels")
    voices.set_defaults(run=cmd_voices)

    for name, run, text in (("plan", cmd_plan, "print what would be sent, without calling the API"),
                            ("generate", cmd_generate, "generate the mp3 files")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--sets", nargs="+", help="only these sets, e.g. names words praise")
        sub.add_argument("--model", action="append", help=f"model id, repeatable (default: {' and '.join(DEFAULT_MODELS)})")
        if name == "generate":
            sub.add_argument("--voice", action="append", help="voice id from the 'voices' command, repeatable (default: the owl's voice)")
            sub.add_argument("--force", action="store_true", help="generate again even if the file exists")
        sub.set_defaults(run=run)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
