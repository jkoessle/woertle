# Operating Wörtle

Use one persistent local directory for all workers. Follow the [proxy and cookie guide](configuration.md) before exposing the service. Monitor `/health`, disk space, write failures and rates of `429` and `503`. The app reports failures and throttling by event, route and status. Configure Gunicorn, proxy and platform access logs separately: avoid recording client addresses, query strings, cookies, bodies, guesses or answers.

## Back up a running game

**Do not copy the live `.db` file alone.** A committed guess or even today’s puzzle can still be in `words.db-wal`. Copying the files one at a time also risks mixing snapshots. SQLite’s online backup reads a consistent state including committed WAL changes.

Run these POSIX shell commands with Python 3.12+ on the database host, as a user with database access. Adjust `DATABASE` to the actual live path; the shell does not read the app’s `.env`. Choose private backup storage outside the served tree and live volume. For Docker, use a maintenance environment with the data volume and separate backup storage mounted.

```sh
umask 077
export DATABASE=data/words.db
export BACKUP_ROOT="$HOME/woertle-backups"
mkdir -p "$BACKUP_ROOT"
export SNAPSHOT="$(mktemp -d "$BACKUP_ROOT/snapshot.XXXXXXXX")"
python3 - <<'PY'
import os, sqlite3
from contextlib import closing
from pathlib import Path

source = Path(os.environ['DATABASE']).resolve(strict=True)
folder = Path(os.environ['SNAPSHOT'])
if not folder.is_absolute() or not folder.is_dir():
    raise SystemExit('Expected an absolute path to an existing directory')
target = folder / 'words.db'
target.touch(exist_ok=False)
with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as live, \
     closing(sqlite3.connect(target)) as backup:
    live.backup(backup, pages=256)
    if backup.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise SystemExit('Snapshot failed integrity check')
print('Verified snapshot:', target)
PY
```

Keep only successful snapshots. Record the capture time, code version and catalog revision alongside each. Encrypt off-host copies and restrict access: backups contain the answer, player identifiers, guesses, address digests **and their key**. Live cleanup does not erase backups. Choose a short retention window and expire copies on every storage tier. More frequent snapshots reduce lost turns; keeping more generations extends exposure but can help recover from corruption discovered late.

## Rehearse a restore

Use the same shell or set `SNAPSHOT` to the absolute directory of a verified backup. Restore into **a new directory**, never onto a running database. The following checks the restored puzzle, deck and boards against the snapshot without printing private values.

```sh
export RESTORE="$(mktemp -d)"
python3 - <<'PY'
import os, sqlite3
from contextlib import closing
from itertools import zip_longest
from pathlib import Path

source = (Path(os.environ['SNAPSHOT']) / 'words.db').resolve(strict=True)
folder = Path(os.environ['RESTORE'])
if not folder.is_absolute() or not folder.is_dir():
    raise SystemExit('Expected an absolute path to an existing directory')
target = folder / 'words.db'
target.touch(exist_ok=False)
with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as backup, \
     closing(sqlite3.connect(target)) as restored:
    backup.backup(restored)
    if restored.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise SystemExit('Restored database failed integrity check')
    for query in ('SELECT day, number, entry, deck FROM daily ORDER BY day',
                  'SELECT id, rows FROM players ORDER BY id'):
        left, right = backup.execute(query), restored.execute(query)
        if any(a != b for a, b in zip_longest(left, right)):
            raise SystemExit('Restored game does not match the snapshot')
print('Verified restore:', target)
PY
```

On an isolated machine with the matching application version, use the **rehearsal copy only**:

```sh
DATABASE="$RESTORE/words.db" uv run --locked python -m woertle.app
```

Check <http://localhost:8080/health> for `{"status":"ok"}`. In a separate browser profile, play a valid turn, restart against the same copy and reload. Check the puzzle number, date and saved feedback. A game request can rotate an older snapshot; the SQL comparison must happen first. Stop the test server and securely dispose of the rehearsal directory. Never promote a copy changed by testing.

## Replace a live database

1. Pause traffic, stop **all** workers and other database users, and preserve the current directory as a rollback unit, including any `-wal` and `-shm` sidecars. Do not delete a WAL to clear a lock.
2. Repeat the verified restore into a fresh, empty persistent directory on the target host. Set ownership and permissions for the service (UID 10001 in Docker). Switch `DATABASE` or the whole volume mount to that directory. Never pair a restored file with old sidecars.
3. Start the matching release, check health and resumed play, then reopen traffic. If verification fails, stop all users again and switch back to the untouched directory and previous release.

A same-day snapshot preserves its saved word but loses subsequent turns and new boards. An older snapshot can draw a **different word for today** and discard the intervening progress. Notify players of the affected time window. Restoring SQLite cannot restore cookies, local preferences or streaks, or undo results already recorded in browsers.

## Release and rollback

1. Use `[project].version` in [pyproject.toml](../pyproject.toml) as the release version, not the browser tooling manifest. Update it and the README badge, run `uv lock` and include the updated `uv.lock` in the release commit. Use a patch for fixes, a minor version for new compatible features and flag breaking changes explicitly.
2. Run the [contribution checks](../CONTRIBUTING.md) on the candidate. Confirm CI, Chromium and accessibility results, the container health check and persistence across a restart. Rehearse restore and compatibility with the previous release on disposable data before tagging.
3. Read the version from the candidate commit and check that `v<version>` is unused:

   ```sh
   version=$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
   git tag --list "v$version"
   ```

4. After review, create an annotated `v<version>` tag on that exact commit. Publish notes covering gameplay, configuration, privacy, data compatibility, recovery steps and known limitations. Retain the previous image, configuration and a verified pre-upgrade snapshot.
5. For rollback, stop traffic and workers. Prefer the previous application and configuration with the current database **only if compatible**; this preserves recent turns. Otherwise use the replacement procedure and disclose any lost progress. Recheck health, cookie continuity and a saved turn before reopening.
