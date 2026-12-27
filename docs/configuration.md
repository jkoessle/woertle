# Configuration

Set process environment variables or copy [`.env.example`](../.env.example) to `.env` in the repository root. Process values take precedence. Restart all workers after changes. Docker does not bake in `.env`; pass `--env-file .env` to `docker run` if needed.

| Variable | Default | Value |
| --- | --- | --- |
| `DATABASE` | `data/words.db` | SQLite file on writable local storage. Relative paths start at the process working directory. |
| `WORD_LIST_PATH` | empty | Optional readable UTF-8 file of [extra guesses](wordlists.md), not answers. |
| `BOARD_LIMIT` | `30` | Positive integer: new boards per client address per minute. |
| `GUESS_LIMIT` | `120` | Positive integer: guess attempts per client address per minute. |
| `SECURE_COOKIE` | `false` | Set `true` to require the `Secure` cookie flag even if the app sees HTTP. |
| `TRUSTED_PROXY` | empty | One immediate proxy IP address, not a hostname, list or subnet. |
| `PUBLIC_ORIGIN` | empty | Optional public HTTPS origin for social preview URLs, e.g. `https://spiel.example.org`. No credentials, trailing slash, path, query or fragment. |

Invalid settings or unusable answer data can prevent startup. Check the named setting, mounted paths and file permissions. The database directory must allow SQLite to create `-wal` and `-shm` files alongside the database. In Docker, mount `/app/data` for the default path.

## HTTPS and proxies

Local HTTP needs no proxy settings. HTTPS requests set `Secure` even with `SECURE_COOKIE=false`. For a public HTTPS site, redirect HTTP to HTTPS at the edge and set `SECURE_COOKIE=true`. A browser that cannot send the cookie will not resume the game.

If TLS terminates at a reverse proxy:

1. Restrict backend access to that proxy. Set `TRUSTED_PROXY` to its **source IP as seen by the application**. In a container this may differ from its public IP.
2. Have the proxy **overwrite** `X-Forwarded-For` with the single client IP and `X-Forwarded-Proto` with the original scheme. Never append to client-supplied values. Strip other client-supplied forwarding headers.
3. Disable Gunicorn’s own forwarded-scheme interpretation (`--forwarded-allow-ips=''` on the shell). Otherwise Gunicorn can change the scheme before Flask checks the peer. Never trust `*`. Leave application forwarding disabled for direct traffic.
4. Verify that HTTPS sets `Secure`, a reload resumes the board and an untrusted request cannot change its identity or scheme via headers. `PUBLIC_ORIGIN` is for metadata, not proxy trust or access control.

## Request limits

All workers sharing the database share two fixed-minute budgets. `GET /api/game` counts only when creating a board; existing boards and `/health` remain readable. Guess attempts count even when the word is invalid. A denial returns [429 with `Retry-After`](api.md#failures-and-retries) without consuming a turn or creating a board.

Players behind one public address share the same budgets. Without correct proxy forwarding, every visitor may share the proxy’s budget. Adjust for shared networks; these limits do not protect against distributed traffic or replace upstream controls.

The limiter does not store raw addresses. SQLite contains a keyed address digest **and the random key**, so treat the data as sensitive, not anonymous. The next counted request after the minute changes prunes expired counters and rotates the key. An idle database can retain them longer, and [backups](operations.md) keep their own copies. Proxy and access logs have separate retention policies.
