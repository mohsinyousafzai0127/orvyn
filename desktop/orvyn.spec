# PyInstaller recipe for Orvyn Studio.exe. Use build_exe.bat, which also copies prompts, the page and so on.
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent

a = Analysis(
    [str(ROOT / "src" / "desktop.py")],
    pathex=[str(ROOT)],
    # Modules that are only imported while Orvyn is running, so PyInstaller cannot always see them.
    hiddenimports=collect_submodules("src") + ["pyttsx3.drivers", "pyttsx3.drivers.sapi5", "comtypes.stream", "pyaudio",
                                               "speech_recognition",
                                               # used by blender_addon/orvyn_bridge.py (the script safety check)
                                               "ast", "builtins", "queue", "socket", "math", "json"],
    # Only the console's "Hey Orvyn" wake word needs these big packages. The app uses its microphone button.
    excludes=["openwakeword", "onnxruntime", "sklearn", "scipy", "sounddevice", "pytest", "tkinter", "PyInstaller"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Orvyn Studio", console=False,
          icon=str(ROOT / "desktop" / "orvyn.ico"))
COLLECT(exe, a.binaries, a.datas, name="Orvyn Studio")
