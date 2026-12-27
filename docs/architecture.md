# How a puzzle survives a restart

[Flask](../woertle/app.py) serves the page, assets and [game API](api.md). The browser renders the board and collects input. Only the server chooses the word, validates turns and scores letters. The installable app can show an offline page, but it does not cache private boards or queue guesses.

## Startup

`woertle.app:create_app(config=None)` builds one application. It reads [settings](configuration.md), applies explicit configuration overrides, loads the [catalogs](wordlists.md) and initializes SQLite. Tests can pass a temporary database, an `ANSWERS_PATH` and a `CLOCK` callable returning an aware datetime. The clock and answer overrides are Python configuration, not public query parameters.

All workers need the same catalogs, time and writable local database directory. SQLite’s write-ahead log (WAL) lets readers see committed snapshots while a writer works. Use Gunicorn’s `--preload` as in the Docker image: one process enables WAL and closes the initialization connection before workers fork. Restart the master process as well as workers after catalog or configuration changes. A separate volume per worker would create different puzzles and independent limits. Do not share a WAL database across hosts via a network filesystem.

## One Berlin day

1. `GET /api/game` resumes the board for the `woertle` cookie or creates a random identifier and empty board. An existing board read does not spend the new-board budget.
2. The first game request for a new Berlin date rotates the puzzle and clears old boards in one transaction. `daily` holds the date, number, a snapshot of the entire dictionary entry and the deck’s played words. The number advances by elapsed calendar days, not by 24-hour intervals. A health probe does not rotate the puzzle.
3. The draw uses unplayed words from the current catalog. When the deck runs out, a new cycle avoids immediately repeating the last answer if another is available. The snapshot keeps the current word and definition stable through a restart or catalog edit.
4. `POST /guess` checks the day and turn under the write lock. `players` stores the guesses and feedback for each identifier. Two submissions for the same turn cannot both advance the board. A lost response calls for a fresh read, not another submission.
5. [Scoring](../woertle/game.py) reserves exact matches, then assigns misplaced matches left to right from the remaining letters. A correct sixth guess wins. Only finished boards include the dictionary entry.

## What clearing storage does

Clearing the cookie disconnects the browser from the current board. Clearing local storage removes preferences and result history, not the board on the server. [Statistics](../woertle/static/stats.js) use one result per Berlin date: turns to win, or zero for a loss. There is no account to sync results between devices.

SQLite also holds [short-lived request counters](configuration.md#request-limits). A [database backup](operations.md) captures server data, not browser cookies or history.
