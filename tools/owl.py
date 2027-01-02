#!/usr/bin/env python3
"""The owl on a Mac: one turn at a time, push-to-talk.

    record (ffmpeg)  ->  transcribe (ElevenLabs Scribe)  ->  think (Claude Haiku)
                     ->  speak (ElevenLabs, streamed)  ->  play (ffplay)

Each stage can be run on its own, so it can be tested without the others:

    python3 tools/owl.py hear FILE.mp3        # transcribe an audio file
    python3 tools/owl.py ask "Hvad er et A?"  # Claude only, answer printed
    python3 tools/owl.py say "Hej med dig."   # speak a line through the speakers
    python3 tools/owl.py turn FILE.mp3        # a whole turn from an audio file
    python3 tools/owl.py talk                 # a conversation with the microphone

No wake word yet: in `talk`, Enter starts and stops the recording.

Keys: ELEVENLABS_API_KEY and ANTHROPIC_API_KEY, from the environment or .env
(or, for Claude, a sign-in made with `ant auth login`). Recordings are temporary
files that are deleted after the turn. Transcripts are printed, never saved.
"""

import argparse
import http.client
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import voice_test as eleven  # the ElevenLabs key, request helper and chosen voice

HERE = Path(__file__).resolve().parent
PROMPT = HERE / "owl_prompt.txt"  # who the owl is and how it speaks
LESSON = None                     # a file from lessons/ with what to practise today, or None

STT_MODEL = "scribe_v2"
TTS_MODEL = eleven.DEFAULT_MODELS[0]
BRAIN_MODEL = "claude-haiku-5-5"
EFFORT = "low"  # how hard Claude thinks before answering; "medium" follows the lesson better and takes about twice as long
MOST_SENTENCES = 5  # the owl never says more than this in one go
LANGUAGE = "da"
MIC = ":0"  # ffmpeg avfoundation audio device; list them with: ffmpeg -f avfoundation -list_devices true -i ""
SENTENCE_END = re.compile(r"[.!?]+[\"')”]*(?=\s)")  # a sentence ends at . ! or ? followed by a space
SPEECH_RATE = 24000  # the voice is fetched as raw 16-bit mono sound at this rate, which plays without delay
VOLUME = 100
_claude = None
SORRY = "Det kan jeg ikke svare på lige nu. Prøv at spørge om noget andet."


def load_env():
    """Copy KEY=VALUE lines from .env into the environment, without overriding it."""
    env = eleven.ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            name, separator, value = line.strip().removeprefix("export ").partition("=")
            if separator and name.strip() and not name.startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


def timed(label, function, *args):
    start = time.monotonic()
    result = function(*args)
    print(f"  [{label}: {time.monotonic() - start:.2f} s]", file=sys.stderr)
    return result


# --- listen -----------------------------------------------------------------

def record(path):
    """Record the microphone to `path` until Enter is pressed. Typing q stops the series."""
    if input("Press Enter and speak (q + Enter to quit) ... ").strip().lower() in ("q", "quit", "exit"):
        raise EOFError
    recorder = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "avfoundation", "-i", MIC, "-ac", "1", "-ar", "16000", str(path)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)  # macOS prints camera warnings here; shown only on failure
    input("Recording. Press Enter when done ... ")
    _, errors = recorder.communicate(b"q")
    if recorder.returncode != 0 or not path.exists():
        sys.exit("Recording failed. Has the terminal been given microphone access in System Settings?\n"
                 + errors.decode("utf-8", "replace")[-500:])


def transcribe(path):
    """Audio file -> Danish text, with ElevenLabs Scribe."""
    boundary = uuid.uuid4().hex
    fields = {"model_id": STT_MODEL, "language_code": LANGUAGE, "tag_audio_events": "false"}
    body = b""
    for name, value in fields.items():
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    body += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{Path(path).name}"\r\n'
             "Content-Type: application/octet-stream\r\n\r\n").encode()
    body += Path(path).read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(eleven.API + "/v1/speech-to-text", data=body, method="POST")
    request.add_header("xi-api-key", eleven.api_key())
    request.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read()).get("text", "").strip()
    except urllib.error.HTTPError as error:
        sys.exit(f"Speech-to-text failed with HTTP {error.code}:\n{error.read().decode('utf-8', 'replace')[:1000]}")
    except urllib.error.URLError as error:
        sys.exit(f"Speech-to-text failed: {error.reason}")


# --- think ------------------------------------------------------------------

def instructions():
    """The owl's persona, followed by today's lesson if one is chosen."""
    text = PROMPT.read_text(encoding="utf-8")
    if LESSON:
        text += "\n\n" + Path(LESSON).read_text(encoding="utf-8")
    return text


def think(history, on_sentence=None):
    """The conversation so far -> the owl's next line. `history` is not changed.

    The answer is streamed, and `on_sentence` is called with each sentence as
    soon as it is complete, so speaking can start before the answer is finished.
    Claude's thinking step stays on, at low effort: without it the first words
    came about a second sooner, but the Danish got sloppier (tried 2027-01-02).
    """
    import anthropic  # imported here so the other stages work without the SDK

    global _claude
    said, pending, spoken, finished = "", "", 0, False
    try:
        _claude = _claude or anthropic.Anthropic()  # one client, so the connection is reused between turns
        with _claude.messages.stream(
            model=BRAIN_MODEL,
            max_tokens=2000,  # thinking counts towards this; the spoken answer is short
            output_config={"effort": EFFORT},
            system=instructions(),
            messages=history,
        ) as stream:
            for text in stream.text_stream:
                if finished:
                    continue  # read to the end, say no more
                pending += text
                while not finished and (match := SENTENCE_END.search(pending)):
                    sentence, pending = pending[:match.end()].strip(), pending[match.end():]
                    said += sentence + " "
                    spoken += 1
                    if on_sentence and sentence:
                        on_sentence(sentence)
                    # The owl stops at its first question, or after MOST_SENTENCES. The prompt asks
                    # for this too, but now and then the model carries on, or starts correcting
                    # itself in the answer, and a child must never hear that.
                    finished = sentence.rstrip('"”').endswith("?") or spoken >= MOST_SENTENCES
            if finished:
                pending = ""
            stop_reason = stream.get_final_message().stop_reason
    except anthropic.AuthenticationError:
        sys.exit("Claude refused the credentials. Sign in with `ant auth login`, or set ANTHROPIC_API_KEY in .env.")
    except anthropic.RateLimitError:
        sys.exit("Claude is rate limited right now. Try again in a moment.")
    except anthropic.APIStatusError as error:
        sys.exit(f"Claude returned an error ({error.status_code}): {error.message}")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach Claude. Check the internet connection.")
    except TypeError as error:  # the SDK raises this when it finds no credentials at all
        sys.exit(f"No credentials for Claude ({error}). Sign in with `ant auth login`, or set ANTHROPIC_API_KEY in .env.")
    rest = pending.strip()
    if stop_reason in ("refusal", "max_tokens"):
        rest = "" if said else SORRY  # never silence: a child should always get an answer
    elif not said and not rest:
        rest = SORRY
    if rest:
        said += rest
        if on_sentence:
            on_sentence(rest)
    return said.strip()


# --- speak ------------------------------------------------------------------

class Speaker:
    """Speaks sentences in the order they arrive, starting as early as possible.

    The voice is streamed: sound starts playing when its first bytes arrive
    (about 0.2 s) instead of when the whole sentence is made (0.5 to 1.2 s,
    measured 2027-01-02). One player runs for the whole answer, and the next
    sentence is fetched while the current one is still playing.
    """

    def __init__(self, started=None):
        self.started = started  # when the child stopped talking, for the timing
        self.texts = queue.Queue()
        self.player = subprocess.Popen(
            ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", str(VOLUME),
             "-f", "s16le", "-ar", str(SPEECH_RATE), "-ch_layout", "mono", "-i", "-"],
            stdin=subprocess.PIPE)
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def say(self, text):
        self.texts.put(text)

    def run(self):
        connection = http.client.HTTPSConnection(eleven.API.removeprefix("https://"), timeout=60)
        headers = {"xi-api-key": eleven.api_key(), "Content-Type": "application/json"}
        path = f"/v1/text-to-speech/{eleven.DEFAULT_VOICE}/stream?output_format=pcm_{SPEECH_RATE}"
        before = ""
        while (text := self.texts.get()) is not None:
            body = {"text": text, "model_id": TTS_MODEL, "language_code": LANGUAGE}
            if before:
                body["previous_text"] = before  # keeps the tone of voice from one sentence to the next
            try:
                connection.request("POST", path, body=json.dumps(body), headers=headers)
                response = connection.getresponse()
                if response.status != 200:
                    print(f"The voice failed with HTTP {response.status}: {response.read()[:500]!r}", file=sys.stderr)
                    continue
                while chunk := response.read(4096):
                    if self.started is not None:
                        print(f"  [first sound: {time.monotonic() - self.started:.2f} s after the recording ended]", file=sys.stderr)
                        self.started = None
                    self.player.stdin.write(chunk)
                    self.player.stdin.flush()
            except (OSError, http.client.HTTPException) as error:
                print(f"The voice failed: {error}", file=sys.stderr)
                return
            before = (before + " " + text).strip()

    def finish(self):
        """Wait until everything said so far has been played."""
        self.texts.put(None)
        self.thread.join()
        try:
            self.player.stdin.close()
        except OSError:
            pass
        self.player.wait()


# --- the turn ---------------------------------------------------------------

def turn(audio, history, quiet=False):
    started = time.monotonic()
    heard = timed("hear", transcribe, audio)
    print(f"Child: {heard}")
    if not heard:
        return
    history.append({"role": "user", "content": heard})
    speaker = None if quiet else Speaker(started)
    answer = timed("think", think, history, speaker.say if speaker else None)
    history.append({"role": "assistant", "content": answer})
    print(f"Owl:   {answer}")
    if speaker:
        speaker.finish()


def main():
    global LESSON
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lesson", help="a lesson file, e.g. lessons/01-a-i-u.txt (goes before the command)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("hear", help="transcribe an audio file").add_argument("file")
    commands.add_parser("ask", help="send text to Claude and print the answer").add_argument("text")
    commands.add_parser("say", help="speak a line through the speakers").add_argument("text")
    one = commands.add_parser("turn", help="a whole turn from an audio file")
    one.add_argument("file")
    one.add_argument("--quiet", action="store_true", help="print the answer, do not speak it")
    commands.add_parser("talk", help="a conversation with the microphone, Enter to start and stop")
    args = parser.parse_args()
    load_env()
    LESSON = args.lesson

    if args.command == "hear":
        print(timed("hear", transcribe, args.file))
    elif args.command == "ask":
        print(timed("think", think, [{"role": "user", "content": args.text}]))
    elif args.command == "say":
        speaker = Speaker(time.monotonic())
        speaker.say(args.text)
        speaker.finish()
    elif args.command == "turn":
        turn(args.file, [], args.quiet)
    elif args.command == "talk":
        history = []
        print("Ctrl+C to stop.")
        try:
            while True:
                with tempfile.TemporaryDirectory() as folder:
                    clip = Path(folder) / "child.wav"
                    record(clip)
                    turn(clip, history)
        except (KeyboardInterrupt, EOFError):
            print("\nFarvel!")


if __name__ == "__main__":
    main()
