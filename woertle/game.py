import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date
from pathlib import Path
from random import SystemRandom
from unicodedata import normalize

DATA = Path(__file__).with_name("data")
WORD = re.compile("[a-zäöüß]{5}")
FIELDS = {"word", "article", "plural", "definition", "example"}


def load_words(answers_path, extra_path=None):
    try:
        with open(answers_path, encoding="utf-8") as source:
            catalog = json.load(source)
    except (OSError, ValueError, RecursionError):
        raise ValueError("ANSWERS_PATH must contain readable UTF-8 JSON") from None
    if not isinstance(catalog, list) or not catalog:
        raise ValueError("ANSWERS_PATH must contain a nonempty array")
    entries = {}
    for index, item in enumerate(catalog, 1):
        if (
            not isinstance(item, dict)
            or item.keys() != FIELDS
            or not all(isinstance(v, str) and v.strip() for v in item.values())
            or not WORD.fullmatch(item["word"])
            or item["article"] not in ("der", "die", "das")
            or item["word"] in entries
        ):
            raise ValueError(f"ANSWERS_PATH has an invalid or duplicate entry #{index}")
        entries[item["word"]] = item
    guesses = set(entries)
    with (DATA / "guesses.csv").open(encoding="utf-8") as source:
        guesses.update(line.strip() for line in source)
    if extra_path:
        try:
            with open(extra_path, encoding="utf-8") as source:
                for line in source:
                    word = normalize("NFC", line.strip()).lower()
                    if WORD.fullmatch(word):
                        guesses.add(word)
        except (OSError, ValueError):
            raise ValueError("WORD_LIST_PATH must be a readable UTF-8 file") from None
    return entries, guesses


def score(target: str, guess: str) -> list[str]:
    remaining = Counter(target)
    feedback = ["absent"] * len(guess)
    for i, letter in enumerate(guess):
        if letter == target[i]:
            feedback[i] = "correct"
            remaining[letter] -= 1
    for i, letter in enumerate(guess):
        if feedback[i] != "correct" and remaining[letter]:
            feedback[i] = "present"
            remaining[letter] -= 1
    return feedback


def connect(path: Path):
    return sqlite3.connect(path, timeout=1)


def init_database(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as db:
        if db.execute("PRAGMA journal_mode = WAL").fetchone() != ("wal",):
            raise ValueError("DATABASE requires write-ahead logging")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS daily (
                day TEXT PRIMARY KEY,
                number INTEGER NOT NULL,
                entry TEXT NOT NULL,
                deck TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS players (
                id TEXT PRIMARY KEY,
                rows TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS limit_key (
                minute INTEGER PRIMARY KEY,
                key BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS limits (
                digest BLOB NOT NULL,
                action TEXT NOT NULL,
                attempts INTEGER NOT NULL,
                PRIMARY KEY (digest, action)
            ) WITHOUT ROWID;
        """)


def daily_puzzle(db, today: date, entries):
    """Rotate the puzzle and expire all progress together under the caller's lock."""
    current = db.execute("SELECT day, number, entry FROM daily").fetchone()
    number, previous, played = 1, None, set()
    if current:
        day, number, snapshot = current
        entry = json.loads(snapshot)
        if day == today.isoformat():
            return number, entry
        number += (today - date.fromisoformat(day)).days
        previous = entry["word"]
        saved = json.loads(db.execute("SELECT deck FROM daily").fetchone()[0])
        # Older decks only recorded unplayed words, not the previous catalog.
        played = {previous} if isinstance(saved, list) else set(saved["played"])
        db.execute("DELETE FROM players")
        db.execute("DELETE FROM daily")

    # Draw from the live catalog so additions need not wait for the next cycle.
    available = [word for word in entries if word not in played]
    if not available:
        played.clear()
        available = [word for word in entries if word != previous or len(entries) == 1]
    word = SystemRandom().choice(available)
    played.add(word)
    entry = entries[word]
    db.execute(
        "INSERT INTO daily (day, number, entry, deck) VALUES (?, ?, ?, ?)",
        (
            today.isoformat(),
            number,
            json.dumps(entry),
            json.dumps({"played": list(played)}),
        ),
    )
    return number, entry


def status(rows, target):
    if rows and rows[-1]["guess"] == target:
        return "won"
    return "lost" if len(rows) >= 6 else "playing"
