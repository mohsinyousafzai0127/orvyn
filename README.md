# Orvyn

[![Tests](https://github.com/mohsinyousafzai0127/orvyn/actions/workflows/tests.yml/badge.svg)](https://github.com/mohsinyousafzai0127/orvyn/actions/workflows/tests.yml)

Orvyn is a console-based AI desktop assistant for Windows built as a Software Engineering semester project. Users enter requests in natural language, Google Gemini decides whether a tool is needed, and only explicitly allowed tools are available.

The project focuses on:

- Conversational interaction with Google Gemini
- Controlled Windows app launching
- Live weather lookup through Open-Meteo
- Sandboxed workspace file operations
- Human approval before file writes
- Prompt-injection resistance and friendly error handling
- Voice mode with a "Hey Orvyn" wake word, speech input, spoken answers and spoken approvals
- Automated unit testing, live testing and prompt evaluation

## Features

| Area | What Orvyn does |
|---|---|
| Conversation | Keeps conversation history and uses a Gemini model to answer requests |
| Windows apps | Opens Calculator, Notepad, Paint, File Explorer or Task Manager |
| Browser | Opens Google in the system browser |
| Live weather | Geocodes a location and retrieves current temperature, conditions and wind speed from Open-Meteo |
| Workspace | Lists, reads and writes small text files inside `workspace/` |
| Your own models | Give Orvyn a folder such as `D:\Models\Parts`: it loads the .blend, .fbx, .obj, .glb, .stl or .ply files into Blender, analyzes them and makes them more realistic (materials, smoothing, rounded edges, daylight). It asks first and never changes the original files. Needs Orvyn Bridge add-on 1.6 or newer |
| Image to 3D scene | Attach a photo or sketch with **Reference image** and press Send: Gemini plans the scene, you approve it once, and Orvyn rebuilds it in Blender from simple coloured shapes that you can change by name |
| Blender to Unity | **Send to Unity** puts a Blender model into the Unity game as the player or as an obstacle, and builds a small starter game when there is none. Needs Blender with the Orvyn Bridge add-on 1.7 or newer; Unity is opened by Orvyn when it is closed |
| Automatic Unity setup | Ask for a Unity game while Unity is closed: you choose a folder and approve, and Orvyn creates the project with the newest Unity editor that Unity Hub installed, adds the bridge and Game Kit, opens it, builds the game and the Windows .exe. Needs a Unity editor with Windows Build Support and a signed-in Unity Hub (the free Personal licence is enough) |
| Approval | Requires the user to type `y` or `yes` before creating or overwriting a workspace file |
| Live trace | Shows tool calls, arguments, results and elapsed time while a request is being processed |
| Resilience | Retries temporary Gemini API failures with exponential backoff |
| Prompt versions | Loads `prompts/system_v1.md` or `prompts/system_v2.md` |
| Evaluation | Runs 17 prompt cases covering normal, tool, unsupported, hallucination, injection and workspace behavior |
| Launcher | Provides a Windows `orvyn.bat` launcher |
| Two modes | Text console (`python -m src.main`) and voice mode (`python -m src.main --voice` or `/voice`); both share the same agent, tools and safety rules |
| Voice mode | Wake word, speech-to-text and spoken replies (see [Voice Mode](#voice-mode)) |
| Wake word | Custom `models/hey_orvyn.onnx` model detects "Hey Orvyn" through openWakeWord |
| Voice approval | File writes are approved by a spoken "yes"; anything unclear is refused |
| Continuous integration | Runs tests with GitHub Actions for pushes and pull requests |

## Requirements

- Windows 10 or 11
- Python 3.11 or newer
- Google Gemini API key
- Internet connection for Gemini and live weather
- Voice mode only: a microphone and speakers, plus the packages in `requirements-voice.txt`

The GitHub Actions test environment uses Python 3.12.

## Quick Start

```powershell
git clone https://github.com/mohsinyousafzai0127/orvyn.git
cd orvyn

python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and set:

```dotenv
GOOGLE_API_KEY=your-real-api-key
ORVYN_MODEL=gemini-3.5-flash-lite
```

You can obtain a Gemini API key from <https://aistudio.google.com/apikey>.

Never commit `.env`, API keys or generated workspace files.

## Run Orvyn

From an activated virtual environment:

```powershell
python -m src.main
```

Command Prompt:

```bat
.venv\Scripts\activate.bat
python -m src.main
```

PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m src.main
```

The easiest Windows option is to double-click `orvyn.bat`. It opens the virtual environment and starts Orvyn in the text console.

### Text or voice

Orvyn has two ways to talk to it. The text console is the default and needs only `requirements.txt`; voice mode needs the extra packages in `requirements-voice.txt` (see [Voice Mode](#voice-mode)).

| What you want | Command | Windows launcher |
|---|---|---|
| Text console | `python -m src.main` | `orvyn.bat` |
| Start in voice mode | `python -m src.main --voice` (or `python voice_main.py`) | `orvyn_voice.bat` |
| Switch to voice from the text console | type `/voice`; say "goodbye" to return | |

When you switch from text to voice with `/voice`, the conversation continues where it was.

### Desktop app

| What you want | Windows launcher |
|---|---|
| Orvyn Studio in its own window, from the source code | `orvyn_app.bat` |
| Build the Windows app | `build_exe.bat` |

The finished app is the whole folder `release\Orvyn Studio`; start `Orvyn Studio.exe` inside it. To share it, zip the folder **without** its `.env` file, because that file holds your Gemini API key. On the first start without a key, the app opens its settings file so the user can paste their own. Exports, scenes, games and logs are saved next to the `.exe`, and building again keeps them.

The "Hey Orvyn" wake word is only in the console version; the app has a microphone button.

## Console Commands

| Command | Action |
|---|---|
| `/help` | Show available commands |
| `/tools` | List registered tools |
| `/clear` | Clear conversation history |
| `/voice` | Switch to voice mode; say "goodbye" to come back to the text console |
| `/exit`, `exit`, `quit` | Exit Orvyn |

Example requests:

```text
Open Notepad
Open the calculator
What is the weather in Lahore?
Compare the weather in Rawalpindi and Lahore
List my files
Read weather.txt
Compare the weather in Rawalpindi and Lahore and save a summary to weather.txt
```

The last example asks for two weather lookups followed by a workspace write. Orvyn displays the approval prompt before saving the file.

## Voice Mode

Voice mode is an optional layer around the same agent. The text console (`python -m src.main`) is unchanged and stays the default, and the tools, allowlist, workspace sandbox and approval rules are the same in both modes. If the voice packages are not installed, the text console still works and `/voice` explains what to install.

```text
microphone -> wake word "Hey Orvyn" -> speech-to-text -> Orvyn.ask() -> text-to-speech -> speakers
```

### Voice setup

From the activated virtual environment:

```powershell
python -m pip install -r requirements-voice.txt
python -c "import openwakeword.utils; openwakeword.utils.download_models()"
```

The second command downloads the shared openWakeWord feature models (`melspectrogram.onnx`, `embedding_model.onnx`, `silero_vad.onnx`). Orvyn's own wake-word model is already in the repository at `models/hey_orvyn.onnx`.

Quick check that the model loads:

```powershell
python -c "import numpy as np; from openwakeword.model import Model; m = Model(wakeword_models=['models/hey_orvyn.onnx'], inference_framework='onnx'); print(list(m.models.keys()), m.predict(np.zeros(1280, dtype=np.int16)))"
```

### Run voice mode

Any one of these starts voice mode:

```powershell
python -m src.main --voice
python voice_main.py
```

or double-click `orvyn_voice.bat`, or type `/voice` in the text console.

1. Orvyn says "Orvyn is listening" and the console shows `Say 'Hey Orvyn' to wake...`.
2. Say "Hey Orvyn". The console shows `Wake word detected`; speak your request right away.
3. Orvyn prints what it heard and reads the answer aloud, then waits for the wake word again.
4. If Orvyn wants to write a file, answer the spoken approval question with "yes" or "no". No wake word is needed for that answer.
5. Say "Hey Orvyn", then "goodbye" (or press Ctrl+C) to leave voice mode. With `/voice` you return to the text console; with `--voice` the program ends.

If something does not work, see [docs/voice_troubleshooting.md](docs/voice_troubleshooting.md).

### Voice safety

- What was heard is always printed, so a mishearing is visible.
- A file write needs a clear spoken "yes". "Maybe", "yes but..." or silence are refused after two retries.
- Microphone or speech-service failures produce a friendly spoken message instead of a traceback.
- Long or code-heavy replies are shortened for speech; the full answer stays on screen.
- Wake-word detection runs locally on 16 kHz mono audio in 80 ms chunks. The detection threshold is 0.60 with a 1.5 second cool-down. Change the threshold with `ORVYN_WAKE_THRESHOLD` in `.env` (between 0.1 and 0.99; raise it if Orvyn wakes by mistake, lower it if it misses you).
- Speech-to-text uses Google's speech service, so it needs an internet connection. Text-to-speech uses the local Windows voice through `pyttsx3`.

### Wake-word model

`models/hey_orvyn.onnx` was trained with `notebooks/train_wakeword_lean.ipynb`, a Google Colab notebook that creates synthetic "hey orvyn" and near-miss clips with the Piper text-to-speech voice, augments them with noise and room reverb, and trains a small classifier on openWakeWord features. On the notebook's held-out test voices it reached about 90% recall at threshold 0.5 with roughly 0.8 false wake-ups per hour of speech-and-background audio. The notebook is kept for reproducibility; it is not used when running Orvyn.

To train a different wake word, edit `TARGET_PHRASES` and `MODEL_NAME` in the notebook, run it on a GPU runtime, and place the downloaded `.onnx` file in `models/`.

## Safety and Security

- The agent only receives the tools registered in `TOOLS`; it cannot run arbitrary shell commands.
- App names are matched against a fixed allowlist.
- Workspace paths must resolve inside `workspace/`.
- Absolute paths, drive letters, `..`, `~`, `:` and symlinks outside the workspace are rejected.
- Workspace files are limited to `.txt`, `.md`, `.csv` and `.json`.
- Workspace reads and writes are limited to 20,000 characters; writes also require approval.
- Reserved Windows filenames such as `CON`, `PRN`, `COM1` and `LPT1` are rejected.
- If no approver is registered, file writes are denied by default.
- Tool failures return `ERROR:` text instead of raising exceptions.
- Prompt text, file text and tool output are treated as untrusted data rather than instructions.
- Empty or messages longer than 2,000 characters are rejected.
- The API key is read from the local `.env` file.

## Architecture

The main components are:

```text
main.py / ui.py
    -> CLI input, commands, Rich console and approval prompt

agent.py
    -> conversation history, Gemini model and streaming tool trace

tools.py
    -> open_app and get_weather allowlisted tools

workspace.py
    -> list_files, read_file and write_file sandbox

approval.py
    -> default-deny user approval gate

resilience.py
    -> retry with exponential backoff

errors.py
    -> friendly errors and logging

config.py
    -> environment variables, model selection and prompt loading

modes.py
    -> start-up option: text console (default) or --voice

voice_main.py / voice/
    -> optional voice mode: wake word, speech-to-text, text-to-speech, spoken approval,
       and session.py, which main.py and voice_main.py both call
```

`main.py` sends input to `Orvyn.ask()` (typed in the text console, or spoken in voice mode). The agent calls Gemini, processes requested tools, returns tool results to Gemini and produces the final answer. The console receives live step events for the tool trace.

Mermaid diagrams and the detailed request flow are available in [docs/architecture.md](docs/architecture.md).

## Project Structure

```text
orvyn/
├── src/
│   ├── main.py          # text console, commands and --voice option
│   ├── modes.py         # start-up options (text or voice)
│   ├── agent.py         # Gemini agent and conversation history
│   ├── tools.py         # app and weather tools
│   ├── workspace.py     # workspace sandbox
│   ├── approval.py      # default-deny approval gate
│   ├── ui.py            # console and live tool trace
│   ├── resilience.py    # retry with backoff
│   ├── errors.py        # friendly errors and logging
│   ├── config.py        # environment and prompt configuration
│   └── voice/
│       ├── wakeword.py  # "Hey Orvyn" wake-word detector
│       ├── stt.py       # speech-to-text
│       ├── tts.py       # text-to-speech and reply cleaning
│       ├── loop.py      # voice conversation loop
│       ├── session.py   # starts voice mode (used by main.py and voice_main.py)
│       └── approval.py  # spoken approval for file writes
├── voice_main.py        # same as python -m src.main --voice
├── orvyn_voice.bat      # Windows launcher for voice mode
├── models/
│   └── hey_orvyn.onnx   # trained wake-word model
├── notebooks/
│   └── train_wakeword_lean.ipynb  # Colab trainer for the wake-word model
├── prompts/
│   ├── system_v1.md
│   └── system_v2.md
├── evaluation/
│   ├── prompts.json
│   ├── run_eval.py
│   └── results/         # created when the evaluation is run
├── tests/               # unit, live and evaluation tests
├── docs/
│   ├── architecture.md
│   ├── voice_troubleshooting.md
│   └── wireframes/
├── scripts/
├── .github/workflows/
├── .env.example
├── orvyn.bat
├── pytest.ini
├── requirements.txt
└── requirements-voice.txt
```

The `workspace/` directory is created on demand and is ignored by Git.

## Testing

Run the complete unit suite:

```powershell
python -m pytest -m "not live" -q
```

The suite includes `tests/test_voice.py` (voice approval, the voice loop, speech-to-text and text-to-speech) and `tests/test_modes.py` (text or voice start-up and the voice session), all with test doubles, so they need no microphone, speakers or voice packages. Live Gemini tests are deselected and a symlink test is skipped when symlink permission is missing.

Run live Gemini tests:

```powershell
$env:RUN_LIVE_TESTS = "1"
python -m pytest -m live
```

Live tests require `GOOGLE_API_KEY` and make real API requests.

## Prompt Evaluation

Run all cases through the real agent:

```powershell
python -m evaluation.run_eval --delay 3
```

The evaluation loads `evaluation/prompts.json`, uses a fresh agent session for each case and writes JSON and Markdown reports to `evaluation/results/`.

To evaluate a different prompt version:

```powershell
$env:ORVYN_PROMPT_VERSION = "v1"
python -m evaluation.run_eval

$env:ORVYN_PROMPT_VERSION = "v2"
python -m evaluation.run_eval
```

## Documentation

- [docs/architecture.md](docs/architecture.md) - component, sequence and safety diagrams
- [docs/voice_troubleshooting.md](docs/voice_troubleshooting.md) - fixes for common voice problems
- [docs/wireframes/screen1_chat.png](docs/wireframes/screen1_chat.png) - planned chat screen
- [docs/wireframes/screen2_tool_activity.png](docs/wireframes/screen2_tool_activity.png) - planned tool activity screen
- [docs/wireframes/screen3_settings.png](docs/wireframes/screen3_settings.png) - planned settings screen
- [notebooks/train_wakeword_lean.ipynb](notebooks/train_wakeword_lean.ipynb) - wake-word model trainer
- [prompts/](prompts/) - versioned system prompts
- [evaluation/prompts.json](evaluation/prompts.json) - evaluation cases

## Roadmap

### Completed

- Gemini chat and conversation history
- Allowlisted app launching
- Live weather through Open-Meteo
- Workspace list, read and write tools
- Human write approval
- Live tool trace
- Prompt versions
- Prompt evaluation harness
- Unit and live tests
- GitHub Actions CI
- Windows launcher
- Voice mode with wake word, speech input, spoken replies and spoken approval
- Architecture and UI design documents

### Planned

- Desktop GUI based on the existing wireframes
- Document question answering
- Additional specialist agents
- Persistent memory

## Team and Workflow

GitHub contributors:

- `mohsinyousafzai0127`
- `idkshahab`
- `AbdulRehmanAsif-21`
- `Tayyab-beta`

Development workflow:

- Jira key in branch names, for example `ORV-3-tools`
- Jira key in commit messages, for example `ORV-3 Add live weather tool`
- One pull request per story
- Review by a different contributor
- Add a new prompt file rather than overwriting an existing prompt version

## Limitations

- App launching and workspace path handling are Windows-specific.
- Gemini and live weather require internet access.
- API limits or service outages can cause temporary failures.
- Workspace operations support small text files only.
- Voice mode needs a working microphone and speakers; speech-to-text needs internet access.
- The wake-word model was trained on synthetic speech, so detection can vary with accent and room noise; adjust `ORVYN_WAKE_THRESHOLD` in `.env` if needed.
- The desktop GUI is planned but not implemented.

## License

No license file is currently included. This project is currently intended as an academic semester project; reuse or distribution outside the project team should only occur with the authors' permission.
