"""The program: a microphone and speakers on one side, the Studio on the other."""

from __future__ import annotations

import argparse
import logging
import random
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent / "studio"))

from ebstudio.client import URL, Client, StudioError, leash, say  # noqa: E402

from . import models, words  # noqa: E402
from .brain import BrainError, Offline, Reply, called, make  # noqa: E402
from .voice import NoSound, Speakers, Voice, loudness  # noqa: E402

ATTENTIVE = 9.0         # seconds after an answer in which it needs no name


class Robot:
    """How the robot looks and moves in a conversation, through the Studio."""

    def __init__(self, studio, seed: int | None = None):
        self.studio, self.random = studio, random.Random(seed)
        self.next_gesture = 0.0

    def face(self, expression: str, seconds: float | None = None) -> None:
        self.studio.call("face", expression=expression, **({} if seconds is None else {"seconds": seconds}))

    def begin(self, reply: Reply) -> None:
        self.face(reply.expression)
        if reply.action is not None:
            command, args = reply.action
            self.studio.call(command, **args)
        if reply.move is not None:
            self.studio.call("play", name=reply.move)
        # While it only talks, it gestures; a move or a pose is a gesture already.
        self.next_gesture = 0.25 if reply.move is None and reply.action is None and reply.say else float("inf")

    def speaking(self, level: float, t: float) -> None:
        """Thirty times a second while it speaks: the eyes follow the voice, and the arms help."""
        self.studio.call("speak", level=round(float(level), 2))
        if t >= self.next_gesture:
            self.next_gesture = t + self.random.uniform(0.7, 1.5)
            r = self.random.uniform
            self.studio.call("joints", head=round(r(-5, 7), 1), body=round(r(-9, 9), 1), left_pitch=round(r(5, 48)),
                             right_pitch=round(r(5, 48)), left_roll=round(r(3, 18)), right_roll=round(r(3, 18)))

    def end(self, reply: Reply) -> None:
        if self.next_gesture != float("inf"):
            self.studio.call("center")
        self.studio.call("speak", level=0)


class Assistant:
    """A conversation: what was heard goes in, and the robot answers."""

    def __init__(self, studio, brain, voice, speakers, language: str, always: bool = False, tell=say, clock=time.monotonic):
        self.robot, self.brain, self.voice, self.speakers = Robot(studio), brain, voice, speakers
        self.language, self.always, self.tell, self.clock = language, always, tell, clock
        self.simple = Offline(language)         # for what needs no model, whatever the brain is
        self.attentive = -1.0                   # until when it needs no name

    def heard(self, text: str) -> Reply | None:
        """Answer, if it was for the robot; else nothing happens, and it is forgotten."""
        named, sure, rest = called(text, self.language)
        listening = self.always or self.clock() < self.attentive
        if not text or not named and not listening:
            return None
        if named and not rest:
            return self.answer(Reply(self.random_phrase("hello"), "listening"))
        quick = self.simple.reply(rest if named else text)
        if named and not sure and not quick.known:
            quick = self.simple.reply(text)     # maybe it was no name: "como vai?" is not "robô, vai"
        # The body's commands and the clock are better done by the rules, at once.
        if isinstance(self.brain, Offline) or quick.action is not None:
            if not quick.known and not sure and not listening:
                return None                     # "roubo" was probably just a robbery
            self.tell(f"“{text}”")
            return self.answer(quick)
        self.tell(f"“{text}”")
        self.robot.face("thinking")
        try:
            return self.answer(self.brain.reply(text))
        except BrainError as e:
            print(f"{e.note}: {e}", flush=True)
            return self.answer(Reply(self.random_phrase("refused" if e.note == "refused" else "trouble"), "sad"))

    def random_phrase(self, kind: str) -> str:
        return self.robot.random.choice(words.PHRASES[self.language][kind])

    def answer(self, reply: Reply) -> Reply:
        self.robot.begin(reply)
        if reply.say:
            sound = self.voice(reply.say)
            levels = loudness(sound, self.voice.rate)
            self.speakers.play(sound, self.voice.rate, lambda i: self.robot.speaking(levels[i], i / 30))
        self.robot.end(reply)
        self.attentive = self.clock() + ATTENTIVE
        return reply


def converse(assistant: Assistant, microphone, segmenter, ears, ended: threading.Event) -> None:
    """Listen and answer until the end."""
    waiting, face = None, "neutral"
    while not ended.is_set():
        now = "attentive" if assistant.clock() < assistant.attentive else "waiting"
        if now != waiting:
            waiting = now
            assistant.tell(now)
            if now == "waiting" and face != "neutral":
                face = "neutral"
                assistant.robot.face(face)
        block = microphone.read()
        if block is None:
            continue
        before = segmenter.speaking
        sound = segmenter.feed(block)
        if segmenter.speaking and not before and now == "attentive":
            face = "listening"
            assistant.robot.face(face)
        if sound is None:
            continue
        if now == "attentive":
            face = "thinking"
            assistant.robot.face(face)
        reply = assistant.heard(ears(sound))
        if reply is not None:
            face, waiting = reply.expression, None
        # What it said itself is not for it.
        microphone.forget()
        segmenter.reset()


def parse(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="voice.py", description="Talk with the robot.")
    parser.add_argument("--brain", choices=("offline", "local", "claude"), default="offline",
                        help="offline: commands, the time, jokes (default); local: a model on this computer (Ollama, "
                             "LM Studio...); claude: Anthropic's API, with your account")
    parser.add_argument("--language", choices=("pt", "en"), default="pt")
    parser.add_argument("--voice", choices=tuple(models.FULL), default=None, help="pt: faber, cadu or jeff; en: kristin")
    parser.add_argument("--always", action="store_true", help="answer to everything, not only when called")
    parser.add_argument("--model", default=None, help="for local and claude: another model")
    parser.add_argument("--url", default=None, help="for local: the server (http://127.0.0.1:11434/v1, Ollama's)")
    parser.add_argument("--gpu", action="store_true", help="listen with a graphics card (NVIDIA, with CUDA)")
    parser.add_argument("--microphone", default=None, help="another sound input: its number or part of its name")
    parser.add_argument("--mute", action="store_true", help="answer without sound")
    parser.add_argument("--type", action="store_true", help="write to it in the terminal instead of speaking")
    parser.add_argument("--studio", default=None, metavar="URL",
                        help=f"the Studio's address (EBSTUDIO_URL, or else {URL}); as its page shows it, if it is on another computer")
    parser.add_argument("--key", default=None, help="the key of a Studio on another computer, if it is not in its address")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)     # started by the Studio
    args = parser.parse_args(argv)
    args.voice = args.voice or models.VOICES[args.language][0]
    if args.voice not in models.VOICES[args.language]:
        parser.error(f"--voice {args.voice} does not speak {args.language}: {', '.join(models.VOICES[args.language])}")
    return args


def main(argv=None) -> int:
    logging.getLogger("faster_whisper").setLevel(logging.ERROR)
    args = parse(argv)
    ended = leash() if args.child else threading.Event()
    studio = Client(args.studio, args.key)
    if not studio.ready():
        return 2
    try:
        brain = make(args.brain, args.language, args.url, args.model)
    except BrainError as e:
        print(e)
        say(e.note)
        return 1
    needed = models.needed(args.voice, ears=not args.type)
    if models.missing(needed):
        say("voice_models")
        try:
            models.fetch(needed)
        except (OSError, ValueError) as e:
            print(e)
            say("no_models")
            return 1
    voice = Voice(models.folder() / f"{models.FULL[args.voice]}.onnx")
    assistant = Assistant(studio, brain, voice, NoSound() if args.mute else Speakers(), args.language, args.always or args.type)
    try:
        if args.type:
            for line in sys.stdin:
                reply = assistant.heard(line.strip())
                print(f"  {reply.say}" if reply else "  ...", flush=True)
            return 0
        from .ears import Ears, Microphone, Segmenter
        ears = Ears(models.folder() / models.EARS, args.language, args.gpu)
        try:
            device = args.microphone
            microphone = Microphone(int(device) if device and device.isdigit() else device)
        except Exception as e:                  # PortAudio's errors, or no PortAudio at all
            print(e)
            say("no_microphone")
            return 1
        try:
            converse(assistant, microphone, Segmenter(), ears, ended)
        finally:
            microphone.close()
    except KeyboardInterrupt:
        pass
    except (OSError, StudioError) as e:
        print(f"the Studio is gone: {e}")
        return 1
    finally:
        try:
            studio.call("face", expression="neutral")
            studio.call("center")
        except (OSError, StudioError):
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
