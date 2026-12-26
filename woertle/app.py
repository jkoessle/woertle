import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from secrets import token_urlsafe
from unicodedata import normalize
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import BadRequest, Conflict, RequestEntityTooLarge

from woertle.game import (
    DATA,
    WORD,
    daily_puzzle,
    init_database,
    load_words,
    score,
    status,
)

BERLIN = ZoneInfo("Europe/Berlin")
COOKIE = "woertle"


def _guess(payload, day, rows, target, words):
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("date"), str)
        or type(payload.get("turn")) is not int
        or not isinstance(payload.get("guess"), str)
    ):
        raise BadRequest("Bitte sende Datum, Versuch und Wort.")
    if payload["date"] != day:
        raise Conflict("Ein neues Rätsel ist da. Bitte lade die Seite neu.")
    if rows is None:
        raise Conflict("Kein Spielstand gefunden. Bitte erlaube Cookies und lade neu.")
    if payload["turn"] != len(rows):
        raise Conflict("Dein Spielstand hat sich geändert. Bitte lade ihn neu.")
    if status(rows, target) != "playing":
        raise Conflict("Dieses Rätsel ist schon beendet.")
    word = normalize("NFC", payload["guess"]).lower()
    if not WORD.fullmatch(word):
        raise BadRequest("Bitte gib fünf Buchstaben ein.")
    if word not in words and word != target:
        raise BadRequest("Dieses Wort steht nicht in der Wortliste.")
    if any(row["guess"] == word for row in rows):
        raise BadRequest("Dieses Wort hast du schon versucht.")
    return word


def create_app(config=None) -> Flask:
    load_dotenv()
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.getenv("DATABASE", "data/words.db"),
        WORD_LIST_PATH=os.getenv("WORD_LIST_PATH"),
        ANSWERS_PATH=DATA / "answers.json",
        CLOCK=lambda: datetime.now(UTC),
        MAX_CONTENT_LENGTH=2048,
    )
    if config:
        app.config.update(config)
    database = Path(app.config["DATABASE"])
    entries, words = load_words(
        app.config["ANSWERS_PATH"], app.config["WORD_LIST_PATH"]
    )
    init_database(database)

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "manifest-src 'self'; worker-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if response.is_json:
            response.cache_control.no_store = True
        return response

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(error):
        return {"error": "Die Anfrage ist zu groß."}, 413

    @app.errorhandler(sqlite3.Error)
    def unavailable(error):
        app.logger.exception("Datenbankfehler")
        return {"error": "Das Spiel ist gerade nicht verfügbar."}, 503

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/sw.js")
    def service_worker():
        return app.send_static_file("sw.js")

    @app.get("/health")
    def health():
        with closing(sqlite3.connect(database)) as db:
            db.execute("SELECT day FROM daily LIMIT 1").fetchone()
        return {"status": "ok"}

    @app.get("/api/game")
    @app.post("/guess")
    def game():
        submitting = request.method == "POST"
        payload = request.get_json(silent=True) if submitting else None
        player = request.cookies.get(COOKIE)
        with closing(sqlite3.connect(database)) as db, db:
            # Read the clock and the player's turn only after acquiring the write lock.
            db.execute("BEGIN IMMEDIATE")
            now = app.config["CLOCK"]().astimezone(BERLIN)
            today = now.date()
            number, entry = daily_puzzle(db, today, entries)
            target = entry["word"]
            saved = db.execute(
                "SELECT rows FROM players WHERE id = ?", (player,)
            ).fetchone()
            rows = json.loads(saved[0]) if saved else None
            if submitting:
                try:
                    word = _guess(payload, today.isoformat(), rows, target, words)
                except (BadRequest, Conflict) as error:
                    return {"error": error.description}, error.code
                rows.append({"guess": word, "feedback": score(target, word)})
                db.execute(
                    "UPDATE players SET rows = ? WHERE id = ?",
                    (json.dumps(rows), player),
                )
            elif rows is None:
                player = token_urlsafe(32)
                rows = []
                db.execute("INSERT INTO players (id, rows) VALUES (?, '[]')", (player,))

        reset = datetime.combine(today + timedelta(days=1), time.min, BERLIN)
        state = status(rows, target)
        board = {
            "date": today.isoformat(),
            "number": number,
            "resetAt": reset.isoformat(),
            "serverTime": now.isoformat(),
            "rows": rows,
            "status": state,
        }
        if state != "playing":
            board["entry"] = entry
        response = jsonify(board)
        if not saved:
            response.set_cookie(
                COOKIE,
                player,
                expires=reset,
                httponly=True,
                secure=request.is_secure,
                samesite="Lax",
            )
        return response

    return app


if __name__ == "__main__":
    create_app().run(port=8080)
