import json
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, time, timedelta
from secrets import token_urlsafe
from ssl import SSLSocket
from unicodedata import normalize
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import BadRequest, Conflict, RequestEntityTooLarge

from woertle.config import address, configure
from woertle.game import (
    WORD,
    connect,
    daily_puzzle,
    init_database,
    load_words,
    score,
    status,
)
from woertle.limits import allow

BERLIN = ZoneInfo("Europe/Berlin")
COOKIE = "woertle"


def _diagnostic(code):
    event = {
        429: "rate_limited",
        503: "database_unavailable",
        500: "internal_error",
    }[code]
    route = request.url_rule.rule if request.url_rule else None
    return json.dumps({"event": event, "route": route, "status": code})


class _GameApp(Flask):
    def log_exception(self, exc_info):
        # Flask's default includes the request path and unredacted exception.
        self.logger.error(_diagnostic(500))


def _client(config):
    peer = address(request.remote_addr)
    # Gunicorn may already have rewritten wsgi.url_scheme for loopback peers.
    sock = request.environ.get("gunicorn.socket")
    secure = isinstance(sock, SSLSocket) if sock is not None else request.is_secure
    if peer and peer == config["TRUSTED_PROXY"]:
        peer = address(request.headers.get("X-Forwarded-For")) or peer
        proto = request.headers.get("X-Forwarded-Proto")
        if proto in ("http", "https"):
            secure = proto == "https"
    return peer or "unknown", secure or config["SECURE_COOKIE"]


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


def _board(now, number, entry, rows, *, new_player=None, secure=False):
    today = now.date()
    reset = datetime.combine(today + timedelta(days=1), time.min, BERLIN)
    state = status(rows, entry["word"])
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
    if new_player:
        response.set_cookie(
            COOKIE,
            new_player,
            expires=reset,
            httponly=True,
            secure=secure,
            samesite="Lax",
        )
    return response


def create_app(config=None) -> Flask:
    app = _GameApp(__name__)
    configure(app.config, config)
    database = app.config["DATABASE"]
    entries, words = load_words(
        app.config["ANSWERS_PATH"], app.config["WORD_LIST_PATH"]
    )
    try:
        init_database(database)
    except (OSError, sqlite3.Error, ValueError):
        raise ValueError("DATABASE could not be initialized") from None

    @app.after_request
    def security_headers(response):
        code = response.status_code
        if code in (429, 503):
            level = logging.ERROR if code == 503 else logging.WARNING
            app.logger.log(level, _diagnostic(code))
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

    @app.errorhandler(sqlite3.Error)
    def unavailable(error):
        return (
            {"error": "Das Spiel ist gerade nicht verfügbar."},
            503,
            {"Retry-After": "1"},
        )

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/sw.js")
    def service_worker():
        return app.send_static_file("sw.js")

    @app.get("/health")
    def health():
        with closing(connect(database)) as db:
            db.execute("SELECT day FROM daily LIMIT 1").fetchone()
        return {"status": "ok"}

    @app.get("/api/game")
    @app.post("/guess")
    def game():
        submitting = request.method == "POST"
        oversized = False
        if submitting:
            # Do not let a slow upload hold the database lock. Count rejected bodies too.
            try:
                payload = request.get_json(silent=True)
            except RequestEntityTooLarge:
                oversized = True
            except RecursionError:
                payload = None

        player = request.cookies.get(COOKIE)
        with closing(connect(database)) as db, db:
            if player and not submitting:
                # One snapshot: never combine a new puzzle with yesterday's guesses.
                now = app.config["CLOCK"]().astimezone(BERLIN)
                snapshot = db.execute(
                    """
                    SELECT number, entry, rows FROM daily JOIN players ON id = ?
                    WHERE day = ?
                    """,
                    (player, now.date().isoformat()),
                ).fetchone()
                if snapshot:
                    number, entry, rows = snapshot
                    return _board(now, number, json.loads(entry), json.loads(rows))

            client, secure = _client(app.config)
            # Recheck the day and the player's turn after acquiring the write lock.
            db.execute("BEGIN IMMEDIATE")
            now = app.config["CLOCK"]().astimezone(BERLIN)
            today = now.date()
            number, entry = daily_puzzle(db, today, entries)
            target = entry["word"]
            saved = db.execute(
                "SELECT rows FROM players WHERE id = ?", (player,)
            ).fetchone()
            rows = json.loads(saved[0]) if saved else None
            if submitting or not saved:
                action = "guess" if submitting else "board"
                limit = app.config["GUESS_LIMIT" if submitting else "BOARD_LIMIT"]
                minute = int(now.timestamp()) // 60
                if not allow(db, client, action, minute, limit):
                    return (
                        {"error": "Zu viele Anfragen. Bitte warte einen Moment."},
                        429,
                        {"Retry-After": str(60 - now.second)},
                    )
            if submitting:
                if oversized:
                    return {"error": "Die Anfrage ist zu groß."}, 413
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

        return _board(
            now,
            number,
            entry,
            rows,
            new_player=None if saved else player,
            secure=secure,
        )

    return app


if __name__ == "__main__":
    create_app().run(port=8080)
