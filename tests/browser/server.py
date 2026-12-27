"""Serve the real game with a disposable puzzle for browser tests and screenshots."""

import argparse
import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from flask import request

from woertle.app import create_app

ANSWER = {
    "word": "apfel",
    "article": "der",
    "plural": "Äpfel",
    "definition": "Eine runde Frucht mit Kerngehäuse.",
    "example": "Der Apfel ist reif.",
}


def clock():
    # Browser cookie expiry uses wall time, so keep the fixture in the future.
    return datetime.fromisoformat(
        request.headers.get("X-Test-Time", "2099-01-05T11:00:00Z")
    )


def serve(root: Path, port: int):
    answers = root / "answers.json"
    answers.write_text(json.dumps([ANSWER]), encoding="utf-8")
    guesses = root / "guesses.txt"
    guesses.write_text("allee\nblume\namsel\ngröße\nbirne\nwolke\n", encoding="utf-8")
    app = create_app(
        {
            "DATABASE": root / "game.db",
            "ANSWERS_PATH": answers,
            "WORD_LIST_PATH": guesses,
            "CLOCK": clock,
            "SECURE_COOKIE": False,
            "TRUSTED_PROXY": "",
            "PUBLIC_ORIGIN": "",
            "BOARD_LIMIT": 30,
            "GUESS_LIMIT": 120,
        }
    )
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4173)
    with TemporaryDirectory() as directory:
        serve(Path(directory), parser.parse_args().port)
