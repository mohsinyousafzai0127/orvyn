"""Command-line options that choose how Orvyn starts: text console (default) or voice mode."""
import argparse
from typing import Optional, Sequence


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """Parse the start-up options. Without options Orvyn starts in the text console."""
    parser = argparse.ArgumentParser(
        prog="orvyn",
        description="Orvyn, an AI agent for 3D modelling in Blender. Starts in the text console unless --voice is given.",
    )
    parser.add_argument(
        "--voice",
        action="store_true",
        help="start in voice mode: say 'Hey Orvyn', then speak your request",
    )
    return parser.parse_args(argv)
