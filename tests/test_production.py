import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from socket import socket
from unittest.mock import patch

from woertle.app import create_app

ENTRY = {
    "word": "apfel",
    "article": "der",
    "plural": "Äpfel",
    "definition": "Eine Frucht.",
    "example": "Ich esse einen Apfel.",
}
GUESS = {"date": "2026-03-29", "turn": 0, "guess": "apfel"}
FORWARDED = {"X-Forwarded-Proto": "https", "X-Forwarded-For": "192.0.2.1"}


class ProductionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.database = root / "game.db"
        self.answers = root / "answers.json"
        self.answers.write_text(json.dumps([ENTRY]), encoding="utf-8")
        self.now = datetime(2026, 3, 29, 1, 0, 51, tzinfo=UTC)
        self.config = {
            "TESTING": True,
            "CLOCK": lambda: self.now,
            "DATABASE": self.database,
            "ANSWERS_PATH": self.answers,
            "WORD_LIST_PATH": "",
            "PUBLIC_ORIGIN": "",
            "TRUSTED_PROXY": "",
            "SECURE_COOKIE": False,
            "BOARD_LIMIT": 1,
            "GUESS_LIMIT": 1,
        }

    def app(self, **overrides):
        return create_app(self.config | overrides)

    def test_bad_settings_fail_at_startup_without_echoing_values(self):
        for name, value in [
            ("BOARD_LIMIT", "0"),
            ("BOARD_LIMIT", True),
            ("GUESS_LIMIT", -2),
            ("GUESS_LIMIT", "secret"),
            ("SECURE_COOKIE", "secret"),
            ("TRUSTED_PROXY", "192.0.2.1,secret"),
            ("TRUSTED_PROXY", "127.0.0.1/8"),
            ("PUBLIC_ORIGIN", "https://secret@example.org"),
            ("PUBLIC_ORIGIN", "http://secret.example"),
            ("PUBLIC_ORIGIN", "https://example.org/"),
            ("PUBLIC_ORIGIN", "https://example.org?secret"),
            ("PUBLIC_ORIGIN", "https://bad host"),
            ("PUBLIC_ORIGIN", "https://example.org:90000"),
            ("DATABASE", self.database.parent),
            ("DATABASE", ""),
            ("WORD_LIST_PATH", self.answers.with_name("secret")),
            ("ANSWERS_PATH", self.answers.with_name("secret")),
        ]:
            with self.subTest(setting=name, value=value):
                with self.assertRaisesRegex(ValueError, name) as raised:
                    self.app(**{name: value})
                self.assertNotIn("secret", str(raised.exception))

    def test_invalid_dictionary_never_reaches_a_player(self):
        for data in (
            [],
            {},
            [ENTRY, ENTRY],
            [ENTRY | {"word": "ÄPFEL"}],
            [ENTRY | {"article": "x"}],
            [ENTRY | {"plural": None}],
            [ENTRY | {"definition": " "}],
            [{k: v for k, v in ENTRY.items() if k != "example"}],
        ):
            with self.subTest(data=data):
                self.answers.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "ANSWERS_PATH") as raised:
                    self.app()
                self.assertNotIn("apfel", str(raised.exception))

    def test_environment_and_explicit_overrides(self):
        settings = {
            "SECURE_COOKIE": "true",
            "BOARD_LIMIT": "1",
            "TRUSTED_PROXY": "",
            "PUBLIC_ORIGIN": "https://example.org:8443",
        }
        with patch.dict(os.environ, settings):
            app = create_app(
                {k: v for k, v in self.config.items() if k not in settings}
            )
            response = app.test_client().get("/api/game")
            self.assertIn("Secure", response.headers["Set-Cookie"])
            self.assertEqual(app.test_client().get("/api/game").status_code, 429)
            override = self.app(BOARD_LIMIT=2).test_client().get("/api/game")
            self.assertNotIn("Secure", override.headers["Set-Cookie"])

    def test_untrusted_forwarder(self):
        app = self.app(TRUSTED_PROXY="192.0.2.9")
        response = app.test_client().get("/api/game", headers=FORWARDED)
        self.assertNotIn("Secure", response.headers["Set-Cookie"])
        forged = app.test_client().get("/api/game", headers={"X-Forwarded-For": "::1"})
        self.assertEqual(forged.status_code, 429)

    def test_gunicorn_cannot_promote_http_from_untrusted_headers(self):
        # Gunicorn trusts loopback by default and may have changed wsgi.url_scheme.
        client = self.app().test_client()
        with socket() as sock:
            response = client.get(
                "/api/game",
                environ_overrides={"gunicorn.socket": sock, "wsgi.url_scheme": "https"},
                headers=FORWARDED,
            )
        self.assertNotIn("Secure", response.headers["Set-Cookie"])

    def test_trusted_proxy_uses_single_client_addresses_and_scheme(self):
        app = self.app(TRUSTED_PROXY="127.0.0.1")
        response = app.test_client().get("/api/game", headers=FORWARDED)
        self.assertIn("Secure", response.headers["Set-Cookie"])
        for ip, code in [
            ("2001:db8::1", 200),
            ("2001:0db8::1", 429),
            ("192.0.2.1", 429),
        ]:
            headers = FORWARDED | {"X-Forwarded-For": ip}
            self.assertEqual(
                app.test_client().get("/api/game", headers=headers).status_code, code
            )
        chain = {"X-Forwarded-For": "::1, ::2", "X-Forwarded-Proto": "https, http"}
        response = app.test_client().get("/api/game", headers=chain)
        self.assertNotIn("Secure", response.headers["Set-Cookie"])
        self.assertEqual(app.test_client().get("/api/game").status_code, 429)

    def test_direct_https_and_forced_cookies(self):
        for scheme, forced in [("http", True), ("https", False)]:
            app = self.app(SECURE_COOKIE=forced, BOARD_LIMIT=2)
            response = app.test_client().get(
                "/api/game", base_url=f"{scheme}://localhost"
            )
            self.assertIn("Secure", response.headers["Set-Cookie"])

    def test_shared_creation_limit(self):
        client = self.app().test_client()
        first = client.get("/api/game")
        second_worker = self.app().test_client().get("/api/game")
        reload = client.get("/api/game")
        self.assertEqual(
            [first.status_code, second_worker.status_code, reload.status_code],
            [200, 429, 200],
        )
        self.assertTrue(second_worker.json["error"])
        self.assertEqual(second_worker.headers["Retry-After"], "9")
        self.assertNotIn("Set-Cookie", second_worker.headers)
        self.assertEqual(client.get("/health").status_code, 200)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM players").fetchone(), (1,)
            )

    def test_invalid_and_oversized_submissions_count_but_never_advance(self):
        client = self.app(GUESS_LIMIT=3).test_client()
        client.get("/api/game")
        self.assertEqual(client.post("/guess", json={}).status_code, 400)
        self.assertEqual(client.post("/guess", json="x" * 2048).status_code, 413)
        stale = client.post("/guess", json=GUESS | {"turn": 1})
        self.assertEqual(stale.status_code, 409)
        blocked = self.app(GUESS_LIMIT=3).test_client().post("/guess", json=GUESS)
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.headers["Retry-After"], "9")
        self.assertEqual(client.get("/api/game").json["rows"], [])
        self.now += timedelta(seconds=9)
        self.assertEqual(client.post("/guess", json=GUESS).json["status"], "won")

    def test_addresses_and_minute_keys_expire_on_next_counted_request(self):
        app = self.app()
        client = app.test_client()
        client.get("/api/game")
        client.post("/guess", json=GUESS)
        with closing(sqlite3.connect(self.database)) as db:
            old = db.execute("SELECT key FROM limit_key").fetchone()
            digest = db.execute(
                "SELECT digest FROM limits WHERE action='board'"
            ).fetchone()
            self.assertNotIn("127.0.0.1", "\n".join(db.iterdump()))
            self.now += timedelta(minutes=1)
            self.assertEqual(app.test_client().get("/api/game").status_code, 200)
            self.assertNotIn(old, db.execute("SELECT key FROM limit_key"))
            self.assertNotIn(digest, db.execute("SELECT digest FROM limits"))
            self.assertEqual(
                db.execute("SELECT action FROM limits").fetchall(), [("board",)]
            )

    def test_existing_board_and_health_remain_readable_during_contention(self):
        client = self.app().test_client()
        first = client.get("/api/game").json
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone(), ("wal",))
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(client.get("/api/game").json, first)
            self.assertEqual(client.get("/health").status_code, 200)
            busy = client.post("/guess", json=GUESS)
            self.assertEqual(busy.status_code, 503)
            self.assertGreater(int(busy.headers["Retry-After"]), 0)
            self.assertTrue(busy.json["error"])
        self.assertEqual(client.post("/guess", json=GUESS).json["status"], "won")

    def test_unexpected_error_does_not_log_path_query_or_exception(self):
        app = self.app(TESTING=False)

        @app.get("/problem/<value>")
        def problem(value):
            raise RuntimeError("private failure")

        with self.assertLogs(app.logger, level="ERROR") as log:
            response = app.test_client().get("/problem/secret?token=private")
        self.assertEqual(response.status_code, 500)
        (record,) = log.records
        self.assertIsNone(record.exc_info)
        event = json.loads(record.getMessage())
        self.assertEqual(event["route"], "/problem/<value>")
        self.assertEqual(event["status"], 500)

    def test_deeply_nested_json_counts_as_an_invalid_submission(self):
        client = self.app().test_client()
        response = client.post(
            "/guess", data="[" * 1024 + "]" * 1024, content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(client.post("/guess", json=GUESS).status_code, 429)

    def test_failed_write_rolls_back_and_logs_only_allowlisted_metadata(self):
        app = self.app()
        client = app.test_client()
        client.get("/api/game")
        with closing(sqlite3.connect(self.database)) as db:
            db.executescript("""
                CREATE TRIGGER reject AFTER UPDATE ON players BEGIN
                    SELECT RAISE(ABORT, 'sensitive database failure');
                END;
            """)
            with self.assertLogs(app.logger, level="WARNING") as log:
                failed = client.post("/guess?secret=query", json=GUESS)
                self.assertEqual(failed.status_code, 503)
                self.assertNotIn("sensitive", failed.text)
                self.assertEqual(client.get("/api/game").json["rows"], [])
                app.test_client().get("/api/game?secret=query")
            events = []
            for record in log.records:
                self.assertIsNone(record.exc_info)
                data = json.loads(record.getMessage())
                self.assertEqual(data.keys(), {"event", "route", "status"})
                self.assertRegex(data["event"], r"^[a-z_]+$")
                events.append((data["route"], data["status"]))
            self.assertEqual(events, [("/guess", 503), ("/api/game", 429)])
            db.execute("DROP TRIGGER reject")
        self.assertEqual(client.post("/guess", json=GUESS).json["status"], "won")
