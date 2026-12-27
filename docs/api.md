# Game API

These examples use an invented session. Keep the `woertle` cookie between requests. Game responses are private JSON with `Cache-Control: no-store`; do not cache them at a proxy or service worker.

## `GET /api/game`

Returns `200` with today’s board, creating one if the cookie is missing or unknown. A new board sets an opaque `HttpOnly`, `SameSite=Lax` cookie expiring at the next Berlin midnight. See [HTTPS settings](configuration.md#https-and-proxies) for `Secure`.

```json
{
  "date": "2030-01-15",
  "number": 42,
  "serverTime": "2030-01-15T12:00:00+01:00",
  "resetAt": "2030-01-16T00:00:00+01:00",
  "rows": [],
  "status": "playing"
}
```

Use the server’s `date` and `rows.length` for the next turn. Use `resetAt` relative to `serverTime`, not the device’s midnight or a fixed 24-hour interval. The UTC offsets can differ on clock-change days.

## `POST /guess`

Send `Content-Type: application/json` and the cookie from the board read. `turn` is a zero-based integer, not a string. For the board above:

```json
{"date":"2030-01-15","turn":0,"guess":"Blume"}
```

A successful submission returns `200` and the **whole** updated board. For example, after a subsequent `{"date":"2030-01-15","turn":1,"guess":"Wolke"}`:

```json
{
  "date": "2030-01-15",
  "number": 42,
  "serverTime": "2030-01-15T12:01:00+01:00",
  "resetAt": "2030-01-16T00:00:00+01:00",
  "rows": [
    {"guess":"blume","feedback":["absent","present","absent","absent","correct"]},
    {"guess":"wolke","feedback":["correct","correct","correct","correct","correct"]}
  ],
  "status": "won",
  "entry": {
    "word": "wolke",
    "article": "die",
    "plural": "Wolken",
    "definition": "Ansammlung feiner Wassertröpfchen oder Eiskristalle in der Luft.",
    "example": "Eine Wolke verdeckt die Sonne."
  }
}
```

Feedback follows letter order. `correct` means in place, `present` means matched elsewhere, `absent` means no unmatched copy remains. `entry` appears only for `won` or `lost` (six unsuccessful guesses).

## Failures and retries

Errors have a German `error` string. Branch on HTTP status, not the wording. For example, a repeated guess returns `400`:

```json
{"error":"Dieses Wort hast du schon versucht."}
```

| Status | Meaning | Client action |
| --- | --- | --- |
| 400 | Invalid JSON or fields, invalid letters, unknown or repeated word | Correct the input; no turn was used. |
| 409 | Date or turn changed, board missing, or game finished | Read the board again with cookies enabled. |
| 413 | Request exceeds the 2,048-byte limit | Reduce the body. |
| 429 | New-board or guess [budget](configuration.md#request-limits) exhausted | Wait for `Retry-After`; no board or turn was allocated. |
| 503 | Database temporarily unavailable | Wait for `Retry-After`, then read the board. |

For `429` and `503`, `Retry-After` is a whole number of seconds. Honor it even on tab focus or midnight rollover. If a submission loses its response, **never replay it automatically**. Fetch `/api/game` first. Clear the draft if it was accepted or the day changed. If another tab played a different word, keep the draft editable while the puzzle is still open.

## `GET /health`

A successful database read returns `200` with `{"status":"ok"}`. This probe neither creates a board nor consumes a budget. A database failure returns `503`. A healthy read does not prove that the volume accepts writes.
