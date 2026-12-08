"""Voice mode for Orvyn. Run from the project folder:  python voice_main.py

This is the same as  python -m src.main --voice  and is kept so the original command still works.
Say "Hey Orvyn", then speak. File writes ask for a spoken "yes". Say "goodbye" to leave.
The text console (python -m src.main) is unchanged.
"""
import sys

from src.main import main

if __name__ == "__main__":
    sys.exit(main(["--voice"]))
