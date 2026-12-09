# Short Voice Sprint

A short sprint that gives Orvyn two ways of use in one project: the existing text console and a new voice mode (wake word "Hey Orvyn", speech input, spoken answers and spoken approval for file writes). The text console stays the default and is unchanged.

| Item | Value |
|---|---|
| Sprint name | Orvyn Sprint 3 - Short Voice Sprint |
| Sprint goal | Orvyn can be used by typing or by voice from the same program, with the same tools and safety rules, tested and documented |
| Dates | 6 Dec 2026 to 8 Dec 2026 |
| Total story points | 20 |
| Team | Four contributors; each has one or two stories with three subtasks each |

## Ways to run Orvyn

| What | Command | Launcher |
|---|---|---|
| Text console (default) | `python -m src.main` | `orvyn.bat` |
| Voice mode | `python -m src.main --voice` or `python voice_main.py` | `orvyn_voice.bat` |
| Switch from text to voice | type `/voice`; say "Hey Orvyn", then "goodbye" to return | |

## Stories and subtasks

The stories and subtasks are in Jira under the sprint "Orvyn Sprint 3 - Short Voice Sprint". Each story gets its own branch `OR-<story key>-<name>` (for example `OR-122-voice-loop`) and every commit starts with the key of its subtask (for example `OR-130 Add spoken approval for file writes`).

| Story | Title | Points | Owner | Subtasks |
|---|---|---|---|---|
| OR-120 V-1 | Wake-word detection ("Hey Orvyn") | 3 | Muhammad Mohsin Khan | OR-124 Add the wake-word model and Colab trainer notebook; OR-125 Add the wake-word detector and voice requirements; OR-126 Verify the model loads and scores audio |
| OR-121 V-2 | Speech-to-text and text-to-speech | 3 | Shahab Khan | OR-127 Add speech-to-text; OR-128 Add text-to-speech with reply cleaning; OR-129 Check speech with a real microphone and speakers |
| OR-122 V-3 | Voice loop, spoken approval and entry point | 5 | Abdul Rehman Asif | OR-130 Add spoken approval for file writes; OR-131 Add the voice conversation loop; OR-132 Add the voice entry point and run the demo |
| OR-123 V-4 | Voice tests and documentation | 2 | mtayyab.me46ceme | OR-133 Add the hardware-free voice tests; OR-134 Document voice mode in the README and architecture; OR-135 Add the sprint document and run the whole suite |
| OR-136 V-5 | Text console and voice mode from one program | 5 | Shahab Khan | OR-138 Add the voice session module and wake-word setting; OR-139 Add the --voice option and the /voice command; OR-140 Add tests for the two modes |
| OR-137 V-6 | Voice launcher, settings and troubleshooting guide | 2 | Muhammad Mohsin Khan | OR-141 Add the voice launcher orvyn_voice.bat; OR-142 Document the voice setting in .env.example; OR-143 Write the voice troubleshooting guide |

## Acceptance criteria

- **V-1:** the model loads through openWakeWord; the detector scores 80 ms audio chunks; one utterance wakes Orvyn once (threshold and cool-down).
- **V-2:** a spoken sentence becomes text; silence or unclear speech returns nothing instead of an error; microphone or service problems give a friendly message; replies are cleaned and shortened before they are spoken.
- **V-3:** the loop prints what it heard, sends it to `Orvyn.ask()`, speaks the reply and stops on "goodbye"; a file write is approved only by a clear spoken "yes"; `python voice_main.py` runs end to end.
- **V-5:** `python -m src.main` still starts the text console; `--voice`, `voice_main.py` and `/voice` start voice mode; `/voice` keeps the conversation and returns to the console; missing voice packages give a clear message; the wake-word threshold can be set with `ORVYN_WAKE_THRESHOLD`.
- **V-6:** `orvyn_voice.bat` starts voice mode; `orvyn.bat` is unchanged; `.env.example` documents the threshold; `docs/voice_troubleshooting.md` covers the common problems.
- **V-4:** voice tests run without a microphone, speakers or voice packages; README and architecture describe both modes; the full non-live suite passes.

## Merge order

1. The `OR-78-docs-update` pull request (architecture base).
2. V-1 and V-2, in any order.
3. V-3 (it imports the wake-word, speech-to-text and text-to-speech modules).
4. V-5 (it builds on V-3 and replaces `voice_main.py` with a short wrapper).
5. V-6 (it needs the `--voice` option).
6. V-4 (the documentation describes the finished program).

## Definition of done

- Branch and commits carry the Jira key; one pull request per story.
- Reviewed and approved by a different contributor.
- `python -m pytest -m "not live" -q` passes after the change.
- Evidence attached to the pull request (command output or screenshot).
- No `.env`, `.venv/`, `logs/` or `workspace/` files committed.

## Demo script

1. Double-click `orvyn.bat`, type `open notepad`, then `/voice`.
2. Say "Hey Orvyn", then "Open calculator".
3. Say "Hey Orvyn", then "What is the weather in Lahore".
4. Say "Hey Orvyn", then "Save a summary to notes.txt"; answer the approval question with "yes".
5. Repeat a write request and answer "maybe"; Orvyn refuses.
6. Say "Hey Orvyn", then "goodbye". You are back in the text console; type `/exit`.
7. Double-click `orvyn_voice.bat` to show that voice mode also starts directly.

## Review and retrospective

To be filled in by the team at the end of the sprint: what was completed, what was carried over, what to improve.
