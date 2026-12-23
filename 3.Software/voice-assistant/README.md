# Voice assistant

Call the robot and talk to it, in Portuguese or English. It listens, answers aloud with a small
robot's voice, and its face and body go with what it says. By itself it knows the body's
commands, the time, the date, jokes and small talk; with a language model, it talks about
anything. Listening and speaking always happen on your computer.

## Start

```bash
pip install -r 3.Software/voice-assistant/requirements.txt     # on Linux also: apt install libportaudio2
```

Then, on the [Studio](../studio/)'s page: *Modes*, *Voice assistant*. Or from a terminal, with the Studio
running:

```bash
python 3.Software/voice-assistant/voice.py
```

The first time it downloads its speech models (547 MB, pinned and checked against their
SHA-256). Then say **"robot"** and what you want: *"Robot, what time is it?"*, *"Hey robot, dance"*.
For 9 seconds after an answer it needs no name. In Portuguese, **"robô"**: *"Robô, conta uma piada"*,
*"Ei robô, levanta os braços"*. Ask it what it can do.

| Option | What it does |
|---|---|
| `--brain offline` | The default: commands, the time, jokes. Nothing leaves the computer |
| `--brain local` | A language model on your computer or network: [Ollama](https://ollama.com), LM Studio, llama.cpp, or any server with the same protocol (`--url`, `--model`) |
| `--brain claude` | [Claude](https://platform.claude.com), with your account: see below |
| `--language en` | English; the default is Portuguese. From the Studio, it is the page's |
| `--voice cadu`, `jeff` | Another Portuguese voice |
| `--always` | Answers to everything, not only when it is called |
| `--gpu` | Listens with an NVIDIA card: answers sooner |
| `--type` | Write to it instead of speaking |
| `--mute`, `--microphone` | Without sound; another microphone |
| `--studio URL` | A Studio [on another computer](../studio/README.md#on-a-server): the address that its page shows in *Phone* |

### A language model

The body's commands and stopping are always understood by the rules, at once. The rest goes to
the model, which answers with what to say, an expression and maybe a move.

- **Local.** Install Ollama and download a model (`ollama pull qwen2.5:7b`, for instance): the
  first one it has is used. Small models answer fast and get facts wrong.
- **Claude.** `pip install anthropic`, then `ant auth login` (or set `ANTHROPIC_API_KEY`). It uses
  `claude-opus-5-5` through Anthropic's API, which is paid. **What you say to the robot goes there
  as text**, and nothing else does: not the sound, nor what it hears that is not for it. If
  the model declines something by mistake, another one answers in the same request
  ([fallbacks](https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback)).

## How it works

```
microphone -> sentences -> Whisper -> was it called? -> brain -> Piper -> speakers
                                      (if not: forgotten)    \-> expression, move, gestures -> Studio
```

- **Sentences.** A sentence starts when it is 10 dB louder than the room, with the half second
  before it, and ends after 0.75 s of quiet. The room's noise is measured all the time.
- **Its name.** The recognition often mishears a short first word, so what sounds like the name
  counts too, but only if a command it knows follows.
- **Its voice** is a recorded one made 16 % higher. The eyes follow how loud it is, and the arms,
  the head and the body make small gestures.
- **It does not hear itself:** while it speaks, it does not listen. It cannot be interrupted.

| File | What |
|---|---|
| `ebvoice/words.py` | What it understands and says without a model: add your own here |
| `ebvoice/brain.py` | Its name, and the three brains |
| `ebvoice/ears.py`, `ebvoice/voice.py` | Listening ([faster-whisper](https://github.com/SYSTRAN/faster-whisper), MIT) and speaking ([Piper](https://github.com/OHF-Voice/piper1-gpl), GPL-3.0) |
| `ebvoice/models.py` | Downloads the speech models, into `models/` |
| `ebvoice/__main__.py` | The program: the conversation, and the robot's body |

The voices come from recordings in the public domain.

**The sound is never saved.** It is in memory only while somebody speaks, and what was not for the
robot is forgotten and not even printed.

## Tests

`python -m pytest 3.Software/voice-assistant`. The language models are tested against made-up servers,
so nothing is sent or paid. With the speech models downloaded, a synthetic voice has a conversation
with it, in memory. [STATUS.md](STATUS.md) says what is verified.
