# Orvyn

[![Tests](https://github.com/mohsinyousafzai0127/orvyn/actions/workflows/tests.yml/badge.svg)](https://github.com/mohsinyousafzai0127/orvyn/actions/workflows/tests.yml)

Orvyn is an AI desktop assistant for Windows that turns plain sentences into 3D models and small games. You write or say what you want; Google Gemini decides which tool is needed; Orvyn builds it in **Blender** or **Unity** and asks you before anything risky. It is a Software Engineering semester project.

![Orvyn Studio: one sentence made a car in Blender and a Unity game with it](docs/images/studio_car_game.png)

*One request, "make a red car and then make a unity coin game where I play as the car", and the steps Orvyn took.*

**Contents:** [Features](#features) · [Requirements](#requirements) · [Quick start](#quick-start) · [Run Orvyn](#run-orvyn) · [Connect Blender](#connect-blender) · [Connect Unity](#connect-unity) · [Using Orvyn](#using-orvyn) · [Build the .exe](#build-the-windows-app-exe) · [Voice mode](#voice-mode) · [Settings](#settings) · [Safety](#safety-and-security) · [Architecture](#architecture) · [Testing](#testing) · [Troubleshooting](#troubleshooting) · [Team](#team-and-workflow)

## Features

### 3D and games

| Feature | What Orvyn does |
|---|---|
| Build in Blender | Makes shapes, ready-made furniture, whole houses and custom models (through a short script you approve), then colours, moves, rotates, scales, saves and exports them |
| Your own models | Loads `.blend`, `.fbx`, `.obj`, `.glb`, `.gltf`, `.stl` and `.ply` files from a folder you name. The original files are only read, never changed |
| Analyze models | Reports size, face count, shading, edges, materials and missing textures |
| Make realistic | Gives models real-looking materials, smooth shading, rounded edges and daylight in one step |
| Image to 3D | Rebuilds an attached photo or sketch as a scene of simple, named, coloured shapes |
| Unity games | Builds a small playable game from a description: colour gates, match the colour, or coin collecting |
| Automatic Unity setup | When Unity is closed, creates the project, adds the Orvyn files and opens it. You only choose the folder and approve |
| Send to Unity | Puts a Blender model into the Unity game as the player or as an obstacle |
| Game as `.exe` | Builds the game as a Windows program that runs without Unity, and starts it for you |

### Assistant

| Feature | What Orvyn does |
|---|---|
| Orvyn Studio | Desktop window with chat, live 3D preview, object list, game builder, exports, activity log and recent chats |
| Conversation | Remembers the conversation and shows every tool call with its result and time |
| Voice | "Hey Orvyn" wake word in the console, a microphone button in the Studio, spoken replies |
| Windows apps | Opens Calculator, Notepad, Paint, File Explorer, Task Manager or the browser |
| Weather | Current weather for any city, from Open-Meteo |
| Workspace files | Lists, reads and writes small text files inside `workspace/` |
| Approval | Asks you before risky steps. Without a clear yes, nothing happens |

## Requirements

| You need | For |
|---|---|
| Windows 10 or 11, Python 3.11 or newer | Everything |
| A Google Gemini API key ([get one here](https://aistudio.google.com/apikey)) and internet | Everything |
| [Node.js](https://nodejs.org) LTS (20.19+ or 22.12+) | Building the Studio page once, from the source code |
| [Blender](https://www.blender.org/download/) 4.2 or newer | 3D models |
| Unity Hub, signed in (the free Personal licence is enough), and a Unity editor with **Windows Build Support** | Games |
| A microphone and speakers | Voice |

Blender and Unity are optional: chat, weather, apps and workspace files work without them. Orvyn was tested with Blender 5.2 and Unity 2022.3, and its Unity code is written for Unity 6 as well.

## Quick start

```powershell
git clone https://github.com/mohsinyousafzai0127/orvyn.git
cd orvyn

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and put in your key:

```dotenv
GOOGLE_API_KEY=your-real-api-key
ORVYN_MODEL=gemini-3.5-flash-lite
```

Then double-click `orvyn_web.bat`. The first start builds the page, which takes about a minute, and opens Orvyn Studio in your browser. After that, `orvyn_app.bat` opens it in its own window.

Never commit `.env` or share your API key.

## Run Orvyn

| What you want | Double-click | Command |
|---|---|---|
| Orvyn Studio in its own window | `orvyn_app.bat` | `python -m src.desktop` |
| Orvyn Studio in the browser | `orvyn_web.bat` | `python -m src.web_server` |
| Text console | `orvyn.bat` | `python -m src.main` |
| Voice console | `orvyn_voice.bat` | `python -m src.main --voice` |

Run the commands from an activated virtual environment:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

All four use the same agent, tools and safety rules. The desktop window also needs the packages in `requirements-desktop.txt`; `orvyn_app.bat` installs them when they are missing.

## Connect Blender

Do this once:

1. In Blender, open **Edit > Preferences > Add-ons > Install from Disk** and choose `blender_addon/orvyn_bridge.py`.
2. Turn on **Orvyn Bridge**. It starts listening by itself.
3. Orvyn Studio now shows "Blender connected". In Blender, press **N** in the 3D view and open the **Orvyn** tab to start or stop the bridge.

After you update Orvyn, install the add-on again. The current version is 1.7.

## Connect Unity

**Automatic (recommended).** Keep Unity Hub installed and signed in, then ask Orvyn for a game. If no Unity project is open, Orvyn:

1. asks you for a folder and for your approval,
2. creates a project with the newest Unity editor that Unity Hub installed,
3. adds the Orvyn Bridge and the Game Kit,
4. starts Unity Hub and opens the project. The first start can take several minutes,
5. continues with your request.

If you choose a folder that already is a Unity project, Orvyn opens it as it is and only adds or updates its own files.

**By hand.** Copy `unity_bridge/Editor` and `unity_bridge/GameKit` into the `Assets` folder of your own project and open it in Unity.

## Using Orvyn

### Example requests

```text
Add a red table and a chair next to it
Build a small house with a blue roof
Load my models from D:\Models\Parts, analyze them and make them realistic
Make a Chameleon Gate game with red, green and blue gates
Make a red car and then make a Unity coin game where I play as the car
Build the game as an exe
What is the weather in Lahore?
Compare the weather in Rawalpindi and Lahore and save a summary to weather.txt
```

### Image to 3D

Press **Reference image**, choose a photo or sketch, and press **Send**. Orvyn plans the scene and asks once before building it. Every part gets a name, so you can continue with "make the roof blue". The result is a simple version of the picture, not an exact copy.

![A sketch of a house, tree and car, and the 3D scene Orvyn made from it](docs/images/image_to_3d.png)

### From Blender to a game

Press **Send to Unity** and choose whether the model is the player or an obstacle. If there is no game yet, Orvyn makes a small starter game. Making a new game removes sent models, so send them again afterwards.

![The finished game, with the car from Blender as the player](docs/images/unity_game.png)

Games use WASD or the arrow keys, Space to jump and R to restart.

### Where your files go

| Folder | Contents |
|---|---|
| `scenes/` | Saved Blender scenes |
| `exports/` | Exported models (`.fbx`, `.obj`, `.glb`) |
| `games/` | Games built as Windows programs |
| `workspace/` | Text files Orvyn may read and write |
| `logs/` | Log files for finding problems |

They are created next to the program when needed, and Git ignores them.

### Console commands

| Command | Action |
|---|---|
| `/help` | Show available commands |
| `/tools` | List registered tools |
| `/clear` | Clear conversation history |
| `/voice` | Switch to voice mode; say "goodbye" to come back |
| `/exit`, `exit`, `quit` | Exit Orvyn |

## Build the Windows app (.exe)

Double-click `build_exe.bat`. It installs what it needs, builds the app in a few minutes and opens the folder `release\Orvyn Studio`. Start `Orvyn Studio.exe` inside it.

- **To share it,** zip the whole folder **without** its `.env` file, because that file holds your API key.
- **On the first start without a key,** the app opens its settings file so the user can paste their own.
- **Building again** replaces only the program. Your settings, exports, scenes and games stay.
- The "Hey Orvyn" wake word is only in the console version; the app has a microphone button.

## Voice mode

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

## Settings

Put these in `.env`. Only the API key is required.

| Setting | Default | Meaning |
|---|---|---|
| `GOOGLE_API_KEY` | none | Your Gemini API key |
| `ORVYN_MODEL` | `gemini-3.5-flash-lite` | Gemini model |
| `ORVYN_PROMPT_VERSION` | `v3` | System prompt from `prompts/` (`v1`, `v2` or `v3`) |
| `ORVYN_3D_APP` | `blender` | 3D app at the start: `blender` or `unity`. The Studio also has a switch for it |
| `ORVYN_ALLOW_SCRIPTS` | `1` | `0` switches custom Blender scripts off |
| `ORVYN_WEB_PORT` | `8765` | Port of the Studio page |
| `ORVYN_WAKE_THRESHOLD` | `0.60` | Wake-word score, from 0.1 to 0.99 |

## Safety and Security

**Orvyn asks first** before it:

- writes a workspace file,
- loads your own models, or changes their look with Make realistic,
- builds a scene from a picture,
- runs a custom Blender script,
- deletes an object or clears the Blender scene,
- replaces a saved scene, an export, a built game or a model in Unity,
- creates or opens a Unity project.

**Other rules:**

- The agent can only use the tools registered in `TOOLS`. It cannot run shell commands.
- If nothing can ask the user, the answer is no.
- App names are matched against a fixed list.
- Workspace paths must stay inside `workspace/`. Absolute paths, drive letters, `..`, `~`, reserved Windows names and links to other places are rejected.
- Workspace files are limited to `.txt`, `.md`, `.csv` and `.json`, with at most 20,000 characters.
- Your own models are only loaded from a full local path. Network paths are refused.
- Orvyn talks to Blender and Unity only on this computer (`127.0.0.1`).
- Tool failures return an `ERROR:` text, so Gemini can report them honestly.
- Prompt text, file text and tool output are treated as data, not as instructions.
- Messages that are empty or longer than 2,000 characters are rejected.

## Architecture

```mermaid
flowchart LR
    U[User] <--> S["Orvyn Studio<br/>React page in a window"]
    U <--> C["Console and voice"]
    S <--> W["web_server.py<br/>FastAPI, WebSocket"]
    W --> A["agent.py"]
    C --> A
    A <--> G["Google Gemini"]
    A --> T["Tools"]
    T --> P{"approval.py<br/>risky steps"}
    P -. asks .-> U
    T <-->|port 9876| B["Blender<br/>Orvyn Bridge add-on"]
    T <-->|port 9877| N["Unity<br/>Orvyn Bridge and Game Kit"]
    T --> F["Windows apps, weather,<br/>workspace files"]
```

The agent sends your request to Gemini, runs the tools Gemini asks for, and returns their results until the answer is ready. Blender and Unity each run a small bridge that receives one JSON command per line and answers with one line.

[docs/architecture.md](docs/architecture.md) has detailed diagrams of the console, approval, retry and voice parts. It was written before the Studio, Blender and Unity features.

### Project structure

```text
orvyn/
├── src/
│   ├── agent.py            # Gemini agent and conversation history
│   ├── config.py           # settings and prompt loading
│   ├── approval.py         # asks the user; no answer means no
│   ├── resilience.py       # retries temporary Gemini failures
│   ├── errors.py           # friendly errors and logging
│   ├── tools.py            # list of all tools; apps and weather
│   ├── workspace.py        # safe text files
│   ├── scene_tools.py      # build, change, save and export 3D objects
│   ├── model_tools.py      # load, analyze and improve your own models
│   ├── picture_tools.py    # image to 3D
│   ├── game_tools.py       # make, build and play Unity games
│   ├── unity_link.py       # send a Blender model to Unity
│   ├── unity_setup.py      # create and open a Unity project
│   ├── blender/client.py   # connection to the Blender and Unity bridges
│   ├── main.py, ui.py, modes.py        # console version
│   ├── web_server.py, web_studio.py    # server behind Orvyn Studio
│   ├── desktop.py          # Orvyn Studio in its own window
│   └── voice/              # wake word, speech input and output
├── web/                    # Orvyn Studio page (React, Vite)
├── blender_addon/          # Orvyn Bridge for Blender
├── unity_bridge/           # Orvyn Bridge (Editor) and Game Kit for Unity
├── desktop/                # .exe build
├── prompts/                # system prompts v1, v2 and v3
├── models/                 # "Hey Orvyn" wake-word model
├── notebooks/              # wake-word training
├── evaluation/             # prompt evaluation
├── scripts/                # manual test helpers
├── tests/                  # automated tests
├── docs/                   # diagrams, voice help, wireframes, images
├── voice_main.py           # same as python -m src.main --voice
├── orvyn_app.bat, orvyn_web.bat, orvyn.bat, orvyn_voice.bat
├── build_exe.bat
└── requirements.txt, requirements-desktop.txt, requirements-voice.txt
```

## Testing

```powershell
python -m pytest -m "not live" -q
```

The tests need no API key, Blender, Unity, microphone or internet: they use stand-ins. GitHub Actions runs them on Linux with Python 3.12 for every pull request and every push to `main`.

Live tests make real Gemini requests and need `GOOGLE_API_KEY`:

```powershell
$env:RUN_LIVE_TESTS = "1"
python -m pytest -m live
```

### Prompt evaluation

```powershell
python -m evaluation.run_eval --delay 3
```

This runs the 25 cases in `evaluation/prompts.json` through the real agent and writes reports to `evaluation/results/`. They cover normal questions, tool use, 3D requests, unsupported requests, hallucination and prompt injection. To compare another prompt, set `$env:ORVYN_PROMPT_VERSION = "v2"` first.

## Troubleshooting

| Problem | What to do |
|---|---|
| "I couldn't connect to the AI service" | Check the internet connection and the API key in `.env`, then restart Orvyn |
| Blender is shown as offline | Open Blender and check that the Orvyn Bridge add-on is on and listening |
| "The add-on is an older version" | Install `blender_addon/orvyn_bridge.py` again and restart Blender |
| "No Unity editor was found" | In Unity Hub, open **Installs > Install Editor** and include Windows Build Support |
| Unity reports a licence problem | Open Unity Hub, sign in, and keep it running |
| The window does not open | Run `orvyn_web.bat` once to build the page |
| Voice problems | See [docs/voice_troubleshooting.md](docs/voice_troubleshooting.md) |

`logs/` has the details of every error.

## Limitations

- The app and its launchers are made for Windows.
- Gemini, weather and speech input need internet, and Gemini has usage limits.
- Image to 3D makes a simplified scene, not an exact copy of the picture.
- Games are small and built from the Game Kit: three game types with coins, gates, hazards and a goal.
- Ready-made furniture, houses, scripts, model import and Image to 3D work only in Blender.
- The wake-word model was trained on synthetic speech, so it can vary with accent and noise.

## Planned

- Document question answering
- Additional specialist agents
- Long-term memory

## Team and Workflow

GitHub contributors:

- `mohsinyousafzai0127`
- `idkshahab`
- `AbdulRehmanAsif-21`
- `Tayyab-beta`

Development workflow:

- A new branch and pull request for every update
- Jira key in branch names and commit messages, for example `ORV-3-tools` and `ORV-3 Add live weather tool`
- Review by a different contributor, and passing tests before merging
- A new prompt file instead of changing an existing prompt version

## License

No license file is included. This is an academic semester project; please ask the authors before reusing or distributing it.
