import json
import re
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier

from woertle.app import create_app
from woertle.game import load_words, score

DATA = Path(__file__).resolve().parents[1] / "woertle" / "data"
APFEL = {
    "word": "apfel",
    "article": "der",
    "plural": "Äpfel",
    "definition": "Eine runde Frucht mit Kerngehäuse.",
    "example": "Der Apfel ist reif.",
}
MISSES = ("allee", "blume", "amsel", "größe", "birne", "wolke")


class WordTests(unittest.TestCase):
    def test_exact_matches_take_priority_over_misplaced_duplicates(self):
        self.assertEqual(
            score("apfel", "allee"),
            ["correct", "present", "absent", "correct", "absent"],
        )
        self.assertEqual(
            score("allee", "seele"),
            ["absent", "present", "absent", "present", "correct"],
        )

    def test_bundled_vocabulary_is_playable(self):
        answers = DATA / "answers.json"
        entries = json.loads(answers.read_text(encoding="utf-8"))
        guesses = (DATA / "guesses.csv").read_text(encoding="utf-8").splitlines()
        words = [entry["word"] for entry in entries]
        for collection in (words, guesses):
            self.assertTrue(collection)
            self.assertEqual(len(collection), len(set(collection)))
            invalid = [w for w in collection if not re.fullmatch("[a-zäöüß]{5}", w)]
            self.assertEqual(invalid, [])
        for entry in entries:
            self.assertEqual(entry.keys(), APFEL.keys())
            self.assertIn(entry["article"], ("der", "die", "das"))
            self.assertTrue(all(value.strip() for value in entry.values()), entry)
        _, accepted = load_words(answers)
        self.assertFalse(set(words) - accepted)
        self.assertFalse(set(guesses) - accepted)


class GameTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.database = root / "data" / "words.db"
        self.answers = root / "answers.json"
        self.answers.write_text(json.dumps([APFEL]), encoding="utf-8")
        extra = root / "extra.txt"
        extra.write_text("\n".join((*MISSES, "ÖÄÜẞE", "abc12")), encoding="utf-8")
        self.now = datetime(2026, 3, 28, 23, 30, tzinfo=UTC)
        self.config = {
            "TESTING": True,
            "DATABASE": self.database,
            "ANSWERS_PATH": self.answers,
            "WORD_LIST_PATH": extra,
            "CLOCK": lambda: self.now,
        }
        self.client = create_app(self.config).test_client()
        self.day = "2026-03-29"

    def submit(self, word, turn):
        return self.client.post(
            "/guess", json={"date": self.day, "guess": word, "turn": turn}
        )

    def test_private_board_and_berlin_spring_reset(self):
        response = self.client.get("/api/game", base_url="https://localhost")
        self.assertEqual(
            response.json,
            {
                "date": self.day,
                "number": 1,
                "resetAt": "2026-03-30T00:00:00+02:00",
                "serverTime": "2026-03-29T00:30:00+01:00",
                "rows": [],
                "status": "playing",
            },
        )
        self.assertTrue(response.cache_control.no_store)
        cookie = self.client.get_cookie("woertle")
        self.assertTrue(cookie.http_only and cookie.secure)
        self.assertEqual(cookie.same_site, "Lax")
        self.assertEqual(cookie.expires, datetime(2026, 3, 29, 22, tzinfo=UTC))

    def test_sixth_guess_can_win_without_prematurely_revealing_the_entry(self):
        self.client.get("/api/game")
        for turn, word in enumerate(MISSES[:5]):
            board = self.submit(word, turn).json
            self.assertEqual(board["status"], "playing")
            self.assertNotIn("entry", board)
            self.assertNotIn("targetCount", board)
        board = self.submit("APFEL", 5).json
        self.assertEqual(board["status"], "won")
        self.assertEqual(board["entry"], APFEL)
        self.assertEqual(
            board["rows"][-1], {"guess": "apfel", "feedback": ["correct"] * 5}
        )
        self.assertEqual(self.submit("wolke", 6).status_code, 409)

    def test_loss_persists_across_restart_and_isolated_players_share_only_word(self):
        self.client.get("/api/game")
        for turn, word in enumerate(MISSES):
            result = self.submit(word, turn)
        self.assertEqual(result.json["status"], "lost")
        self.assertEqual(result.json["entry"], APFEL)
        self.assertEqual(self.submit("apfel", 6).status_code, 409)
        other = create_app(self.config).test_client()
        self.assertEqual(other.get("/api/game").json["rows"], [])
        payload = {"guess": "apfel", "date": self.day, "turn": 0}
        first = other.post("/guess", json=payload)
        self.assertEqual(first.json["status"], "won")
        other.set_cookie("woertle", self.client.get_cookie("woertle").value)
        self.assertEqual(other.get("/api/game").json, result.json)

    def test_invalid_requests_never_consume_a_turn(self):
        self.client.get("/api/game")
        valid = {"date": self.day, "guess": "apfel", "turn": 0}
        invalid = [[], {}, "apfel", {"guess": "apfel", "attempts": 5}]
        invalid.extend(valid | {"turn": turn} for turn in (False, 0.0, "0", None))
        invalid.extend(
            valid | {"guess": word}
            for word in (None, [], 7, "", "apfe", "apfelx", "abc12", "qqqqq")
        )
        for payload in invalid:
            with self.subTest(payload=payload):
                response = self.client.post("/guess", json=payload)
                self.assertEqual(response.status_code, 400)
                self.assertTrue(response.json["error"])
        for body in ("{", "null", "[1, 2]"):
            response = self.client.post(
                "/guess", data=body, content_type="application/json"
            )
            self.assertEqual(response.status_code, 400)
            self.assertTrue(response.json["error"])
        self.assertEqual(self.submit("allee", 5).status_code, 409)
        result = self.client.post(
            "/guess", json=valid | {"attempts": 6, "guess": "allee"}
        )
        self.assertEqual(result.json["status"], "playing")
        self.assertEqual(len(result.json["rows"]), 1)

    def test_normalization_and_duplicate_rejection(self):
        self.client.get("/api/game")
        result = self.submit("O\u0308ÄÜẞE", 0)
        self.assertEqual(result.json["rows"][0]["guess"], "öäüße")
        duplicate = self.submit("öäüße", 1)
        self.assertEqual(duplicate.status_code, 400)
        self.assertTrue(duplicate.json["error"])
        self.assertEqual(self.submit("allee", 0).status_code, 409)
        self.assertEqual(self.submit("apfel", 1).json["status"], "won")

    def test_concurrent_workers_cannot_accept_two_guesses_for_one_turn(self):
        self.client.get("/api/game")
        second = create_app(self.config).test_client()
        second.set_cookie("woertle", self.client.get_cookie("woertle").value)
        barrier = Barrier(2, timeout=5)

        def play(client, word):
            barrier.wait()
            payload = {"date": self.day, "guess": word, "turn": 0}
            return client.post("/guess", json=payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(play, (self.client, second), MISSES[:2]))
        winner, stale = sorted(results, key=lambda response: response.status_code)
        self.assertEqual((winner.status_code, stale.status_code), (200, 409))
        self.assertTrue(stale.json["error"])
        self.assertEqual(len(winner.json["rows"]), 1)
        self.assertEqual(self.client.get("/api/game").json, winner.json)

    def test_stale_board_cannot_play_tomorrow_and_old_guesses_are_purged(self):
        self.client.get("/api/game")
        self.submit("allee", 0)
        old = self.client.get_cookie("woertle").value
        self.now = datetime(2026, 3, 29, 22, tzinfo=UTC)
        self.assertEqual(self.submit("apfel", 1).status_code, 409)
        board = self.client.get("/api/game").json
        self.assertEqual(board["date"], "2026-03-30")
        self.assertEqual(board["number"], 2)
        self.assertEqual(board["rows"], [])
        self.assertNotEqual(self.client.get_cookie("woertle").value, old)
        with closing(sqlite3.connect(self.database)) as db:
            saved = db.execute("SELECT 1 FROM players WHERE id = ?", (old,)).fetchone()
            self.assertIsNone(saved)

    def test_autumn_reset_accounts_for_the_extra_hour(self):
        self.now = datetime(2026, 10, 24, 22, tzinfo=UTC)
        board = self.client.get("/api/game").json
        self.assertEqual(board["date"], "2026-10-25")
        self.assertEqual(board["resetAt"], "2026-10-26T00:00:00+01:00")

    def test_answer_cycle_survives_restarts_and_does_not_repeat_at_boundary(self):
        data = json.loads((DATA / "answers.json").read_text(encoding="utf-8"))
        sample = data[:3]
        self.answers.write_text(json.dumps(sample), encoding="utf-8")
        words = {entry["word"] for entry in sample}
        played = []
        for _ in range(6):
            self.client = create_app(self.config).test_client()
            self.day = self.client.get("/api/game").json["date"]
            for turn, word in enumerate(sorted(words)):
                board = self.submit(word, turn).json
                if board["status"] == "won":
                    played.append(word)
                    break
            self.now += timedelta(days=1)
        self.assertEqual(set(played[:3]), words)
        self.assertEqual(set(played[3:]), words)
        self.assertNotEqual(played[2], played[3])

    def test_expanding_pool_preserves_today_and_uses_new_words_before_repeats(self):
        data = json.loads((DATA / "answers.json").read_text(encoding="utf-8"))
        sample = [entry for entry in data if entry["word"] != "wolke"][:4]
        self.answers.write_text(json.dumps(sample[:2]), encoding="utf-8")
        self.client = create_app(self.config).test_client()
        self.client.get("/api/game")
        self.submit("wolke", 0)
        today = self.client.get("/api/game").json
        cookie = self.client.get_cookie("woertle")

        self.answers.write_text(json.dumps(sample), encoding="utf-8")
        self.client = create_app(self.config).test_client()
        self.client.set_cookie("woertle", cookie.value)
        self.assertEqual(self.client.get("/api/game").json, today)
        words = [entry["word"] for entry in sample]
        played = []
        for _ in sample:
            self.day = self.client.get("/api/game").json["date"]
            start = 0 if played else 1
            for turn, word in enumerate(words, start):
                if self.submit(word, turn).json["status"] == "won":
                    played.append(word)
                    break
            self.now += timedelta(days=1)
        self.assertCountEqual(played, words)

    def test_startup_preserves_legacy_data(self):
        database = self.database.with_name("legacy.db")
        with closing(sqlite3.connect(database)) as db:
            db.executescript("""
                CREATE TABLE words (word TEXT PRIMARY KEY, used INTEGER DEFAULT 0);
                INSERT INTO words VALUES ('wolke', 1);
                CREATE TABLE used_words (date TEXT PRIMARY KEY, word TEXT NOT NULL);
                INSERT INTO used_words VALUES ('2024-01-01', 'wolke');
            """)
            client = create_app(self.config | {"DATABASE": database}).test_client()
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/api/game").json["rows"], [])
            self.assertEqual(
                db.execute("SELECT * FROM words").fetchall(), [("wolke", 1)]
            )
            self.assertEqual(
                db.execute("SELECT * FROM used_words").fetchall(),
                [("2024-01-01", "wolke")],
            )
