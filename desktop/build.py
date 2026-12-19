"""Build the Orvyn Studio desktop app into release/Orvyn Studio (run by build_exe.bat).

Building again replaces only the program. Your .env, exports, games, scenes and chats in that folder stay.
The API key is never copied into the app.
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "Orvyn Studio"
# Everything the app reads from its own folder at run time.
RESOURCES = ["prompts", "models", "blender_addon", "unity_bridge", "web/dist", ".env.example"]
PROGRAM = ["_internal", f"{APP_NAME}.exe"]


def page_is_current(root: Path = ROOT) -> bool:
    """Is web/dist built, and newer than the page's source files?"""
    page = root / "web" / "dist" / "index.html"
    sources = [p for p in (root / "web" / "src").rglob("*") if p.is_file()] + [root / "web" / "index.html"]
    return page.exists() and all(p.stat().st_mtime <= page.stat().st_mtime for p in sources if p.exists())


def build_page() -> None:
    npm = shutil.which("npm")
    if npm:
        for command in (["install"], ["run", "build"]):
            subprocess.run([npm, *command], cwd=ROOT / "web", check=True)
    elif (ROOT / "web" / "dist" / "index.html").exists():
        print("NOTE: the page's source files are newer than web/dist, but Node.js is not installed, "
              "so the existing page is used.")
    else:
        raise SystemExit("The page is not built yet. Install Node.js LTS from https://nodejs.org and try again.")


def install(built: Path, target: Path, root: Path = ROOT) -> None:
    """Put the new program and its resources in target without touching the user's own files there."""
    target.mkdir(parents=True, exist_ok=True)
    for name in PROGRAM + RESOURCES:
        source = (built if name in PROGRAM else root) / name
        place = target / name
        if place.is_dir():
            shutil.rmtree(place)
        if source.is_dir():
            shutil.copytree(source, place, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(source, place)


def main() -> int:
    if not page_is_current():
        build_page()
    work = ROOT / "build"
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN",
                    "--workpath", str(work / "work"), "--distpath", str(work / "out"),
                    str(ROOT / "desktop" / "orvyn.spec")], cwd=ROOT, check=True)
    target = ROOT / "release" / APP_NAME
    try:
        install(work / "out" / APP_NAME, target)
    except PermissionError:
        raise SystemExit("Close Orvyn Studio first, then build again.")
    print(f"\nDone: {target / (APP_NAME + '.exe')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
