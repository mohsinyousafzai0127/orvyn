# Orvyn Architecture (Sprint 2)

Diagrams are written in Mermaid, so GitHub renders them directly.

## 1. Components

```mermaid
flowchart LR
    U[User] <--> UI["ui.py<br/>rich console and live trace"]
    CLI["main.py<br/>CLI loop and commands"] --> UI
    CLI --> A["agent.py<br/>Orvyn agent"]
    A <--> G["Gemini<br/>Google AI platform"]
    A --> T{{"tools.py<br/>allowlist"}}
    T --> APP["open_app<br/>allowed Windows apps"]
    T --> W["get_weather<br/>Open-Meteo API"]
    T --> WS["workspace.py<br/>list_files, read_file, write_file"]
    WS --> AP{"approval.py<br/>user approves writes"}
    AP -- yes --> FS[("workspace/ folder")]
    AP -- no --> DENY["write refused"]
    AP -. registered approver .-> UI
    A --> R["resilience.py<br/>retry with backoff"]
    A --> E["errors.py<br/>friendly messages and logging"]
    C["config.py<br/>key, model, prompt version"] --> A
    P["prompts/system_v2.md"] --> C
```

**Rationale:** the agent is the only module that talks to Gemini. Tools, retry, approval and the console are separate modules, so each can be tested without the API.

## 2. Tool-use sequence (single tool)

```mermaid
sequenceDiagram
    actor User
    participant UI as main.py and ui.py
    participant Agent as Orvyn agent
    participant LLM as Gemini
    participant Tool as tools.py
    User->>UI: Open notepad
    UI->>Agent: ask(text, on_step)
    Agent->>Agent: validate input (empty, too long)
    Agent->>LLM: history + system prompt v2
    LLM-->>Agent: tool call open_app("notepad")
    Agent->>UI: on_step(tool_call)
    Agent->>Tool: open_app("notepad")
    Tool-->>Agent: "Notepad opened." or "ERROR: ..."
    Agent->>UI: on_step(tool_result)
    Agent->>LLM: tool result
    LLM-->>Agent: final answer (reports ERROR honestly)
    Agent-->>UI: reply
    UI-->>User: answer panel
```

**Rationale:** tools return text instead of raising, so the model sees failures and can report them instead of claiming success.

## 3. Multi-step task with approval

Example request: "Compare the weather in Rawalpindi and Lahore and save a summary to weather.txt".

```mermaid
sequenceDiagram
    actor User
    participant UI as main.py and ui.py
    participant Agent as Orvyn agent
    participant LLM as Gemini
    participant Tools as tools.py and workspace.py
    participant AP as approval.py
    User->>UI: request
    UI->>Agent: ask(text, on_step)
    loop until the model gives a final answer
        Agent->>LLM: history and results so far
        LLM-->>Agent: next tool call or final answer
        Agent->>UI: on_step(tool_call)
        Agent->>Tools: run the tool
        opt the tool is write_file
            Tools->>AP: request_approval(description)
            AP->>UI: ask_approval(description)
            UI->>User: Allow? [y/N]
            User-->>UI: answer
            UI-->>AP: true or false
            AP-->>Tools: true or false
        end
        Tools-->>Agent: result text or ERROR
        Agent->>UI: on_step(tool_result)
    end
    Agent-->>UI: final answer
    UI-->>User: answer panel and summary line
```

**Rationale:** each step depends on the real result of the one before, and the user sees every step as it happens instead of only the final text.

## 4. Approval and path safety

```mermaid
flowchart TD
    R["write_file called"] --> N{"Safe name?<br/>no .. , no absolute path,<br/>no drive letter, no ~"}
    N -- no --> E1["ERROR returned, nothing written"]
    N -- yes --> I{"Resolves inside workspace/<br/>(symlinks followed)?"}
    I -- no --> E1
    I -- yes --> T{"Allowed type?<br/>.txt .md .csv .json<br/>and not a reserved Windows name"}
    T -- no --> E1
    T -- yes --> L{"Text within 20,000 characters?"}
    L -- no --> E1
    L -- yes --> A{"Approver registered<br/>and user answers y or yes?"}
    A -- no --> E2["ERROR: not approved, nothing written"]
    A -- yes --> W["Create or overwrite the file"]
    W --> OK["Return: Saved N characters to workspace/name"]
```

**Rationale:** the safe answer is always no, and tools return ERROR text instead of raising, so Orvyn can report a refusal honestly. Unit tests and the evaluation runner register no approver, so they can never write by accident.

## 5. Retry and error flow

```mermaid
flowchart TD
    S[Send request to Gemini] --> OK{Success?}
    OK -- yes --> R[Return reply]
    OK -- no --> C{"Transient error?<br/>rate limit, timeout, 503"}
    C -- no --> F[Friendly error message]
    C -- yes --> N{Attempts left?}
    N -- yes --> B["Wait 1s, 2s, ..."] --> S
    N -- no --> F
```

**Rationale:** temporary problems should not force the user to retype; bad API keys and unknown errors fail fast.

## 6. Console output (Sprint 2 sample)

Illustrative values; the panel borders are drawn in plain ASCII here.

```
You > Compare the weather in Rawalpindi and Lahore and save a summary to weather.txt
  Step 1  get_weather(location='Rawalpindi')
    ok Weather in Rawalpindi, Pakistan: 20.0C, clear sky, wind 5.0 km/h  (0.4s)
  Step 2  get_weather(location='Lahore')
    ok Weather in Lahore, Pakistan: 21.0C, clear sky, wind 6.0 km/h  (0.4s)
  Step 3  write_file(filename='weather.txt', content='Both cities are clear and warm today.')
+------------------------ Approval needed ------------------------+
| Orvyn wants to create workspace/weather.txt (37 characters).    |
| Preview: Both cities are clear and warm today.                  |
+-----------------------------------------------------------------+
Allow? [y/N] y
    ok Saved 37 characters to workspace/weather.txt.  (2.6s)
+------------------------------ Orvyn ------------------------------+
| Both cities are clear and warm. I saved a summary to weather.txt. |
+-------------------------------------------------------------------+
3 tool calls: get_weather, get_weather, write_file | 4.1s
```

**Rationale:** the trace makes the agent's work visible, which builds trust and makes failures easy to explain in the demo.

## 7. UI wireframes for Sprint 4

Image files are in `docs/wireframes/`.

![Screen 1: Chat](wireframes/screen1_chat.png)

![Screen 2: Tool activity](wireframes/screen2_tool_activity.png)

![Screen 3: Settings](wireframes/screen3_settings.png)

Text versions of the same screens:

### Screen 1: Chat
```
+--------------------------------------------------+
| Orvyn                              [Settings]    |
+--------------------------------------------------+
| You:   Open notepad                              |
| Orvyn: Notepad opened.                           |
| You:   Weather in Lahore?                        |
| Orvyn: Weather in Lahore, Pakistan: ...          |
|                                                  |
+--------------------------------------------------+
| [ Type a message...                    ] [Send]  |
+--------------------------------------------------+
```

### Screen 2: Tool activity panel
```
+--------------------------------------------------+
| Tool activity                                    |
+--------------------------------------------------+
| 10:41  open_app(notepad)        OK     0.2 s     |
| 10:42  get_weather(Lahore)      OK     0.9 s     |
| 10:43  write_file(todo.txt)     ASKED  approved  |
| 10:44  open_app(regedit)        REFUSED          |
+--------------------------------------------------+
```

### Screen 3: Settings
```
+--------------------------------------------------+
| Settings                                         |
+--------------------------------------------------+
| Model:           [ gemini-3.6-flash  v ]         |
| Prompt version:  [ v2 v ]                        |
| Allowed apps:    [x] Calculator [x] Notepad ...  |
| Workspace:       workspace/   [Open folder]      |
| [Clear conversation]                [Save]       |
+--------------------------------------------------+
```

## 8. Voice mode

Voice mode is a thin layer around the same agent. It can be started three ways: `python -m src.main --voice`, `python voice_main.py` (the same thing), or `/voice` inside the text console. All three call `voice/session.py`, which passes `Orvyn.ask()` to the voice loop as a plain function, so `agent.py`, `tools.py` and `workspace.py` are unchanged. The text console stays the default.

```mermaid
sequenceDiagram
    actor User
    participant WW as voice/wakeword.py
    participant STT as voice/stt.py
    participant Loop as voice/loop.py
    participant Agent as Orvyn agent
    participant TTS as voice/tts.py
    participant VA as voice/approval.py
    WW->>WW: listen for "Hey Orvyn" (hey_orvyn.onnx)
    Note over User,TTS: Started by --voice, voice_main.py or /voice (session.py)
    User->>WW: Hey Orvyn
    WW->>STT: wake word detected
    User->>STT: spoken request
    STT->>Loop: text
    Loop->>Agent: ask(text)
    opt the agent calls write_file
        Agent->>VA: approval request
        VA->>TTS: speak short description
        User->>VA: yes or no
        VA-->>Agent: true only for a clear yes
    end
    Agent-->>Loop: reply
    Loop->>TTS: speak cleaned reply
    TTS-->>User: spoken answer
```

**Rationale:** the voice layer only converts speech to text and text to speech. File writes still pass through the default-deny approval gate, and an unclear spoken answer counts as "no".

