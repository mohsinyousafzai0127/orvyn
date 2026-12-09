# Voice mode troubleshooting

Start voice mode with `python -m src.main --voice`, `python voice_main.py`, `orvyn_voice.bat`, or `/voice` inside the text console. The text console always keeps working, even when voice is not set up.

## Orvyn says voice mode needs the voice packages

Install them inside the activated virtual environment, then download the shared wake-word feature models once:

```powershell
python -m pip install -r requirements-voice.txt
python -c "import openwakeword.utils; openwakeword.utils.download_models()"
```

## Orvyn could not load the wake-word model

- Check that `models/hey_orvyn.onnx` exists in the project folder.
- Run the model check from the README (Voice Mode, Voice setup). It should print `hey_orvyn` and a score close to 0.
- Repeat the `download_models()` command above.

## "I could not open a microphone"

- In Windows Settings, open Sound, and make sure the correct input device is the default.
- Close other apps that use the microphone (calls, recorders).
- Check Windows Privacy settings allow desktop apps to use the microphone.

## "The speech service is not reachable"

Speech-to-text uses Google's online service. Check the internet connection. Wake-word detection itself runs on your computer.

## Orvyn does not wake up, or wakes by mistake

Set `ORVYN_WAKE_THRESHOLD` in `.env`, between 0.1 and 0.99 (default 0.60).

- Misses you: lower it, for example `0.45`, and speak clearly at normal volume.
- Wakes by mistake: raise it, for example `0.75`.

The model was trained on synthetic voices, so results vary with accent and background noise.

## Orvyn hears the wrong words

The console always prints what was heard. Speak right after the wake-word message, in short sentences. A file write is only approved by a clear "yes"; anything else is refused.

## No sound from Orvyn

Replies are read with the Windows voice (pyttsx3). Check the output device and volume. The full answer is always printed on screen too.

## Back to the text console

Say "Hey Orvyn", then "goodbye". Started with `/voice`, you return to the text console; started with `--voice`, the program ends. Ctrl+C also leaves voice mode.
