# Voice assistant - status

## Verified

| What | How | Result |
|---|---|---|
| Understanding commands, end to end | Two synthetic voices, ten commands in Portuguese, five times each, in a quiet room | 97 of 100 understood; the others were not answered |
| A whole conversation | The same, in a test: called, answered, a sentence that was not for it, called again | It answers what is for it and does not hear itself |
| The rules, the time, the date, its name | Unit tests, in both languages | |
| A local language model | `qwen2.5:3b` on Ollama 0.32, on the processor, by hand; a made-up server in the tests | It keeps to the form. That model's facts are often wrong |
| Claude | Anthropic's SDK, up to the request, with made-up answers | The request, the conversation's history, declined answers and errors |
| Linux | All the tests, with the speech models, in a temporary folder on Debian 13. The CI runs those without the models, to save its disk | The same as on Windows |
| Its cost | Windows 10, 8 threads | About 2 s from the end of a sentence to the answer |

## Not verified yet

- **Real people** and a real microphone: other voices, accents, distances and noise.
- **A real answer from Claude**: it needs an account.
- `--gpu`.
- A microphone and speakers on Linux.
