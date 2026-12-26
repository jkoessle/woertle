# Wörtle

Guess the five-letter German word in six tries. Ä, Ö, Ü and ß each count as
one letter. Everyone gets the same puzzle until midnight in Europe/Berlin.
After the game, read the German dictionary entry or share a spoiler-free result.

No account is needed. An anonymous cookie links your browser to today's guesses
on the server. Statistics and streaks stay in your browser. You can install
Wörtle from supported browsers, but playing requires a connection to the server.

## Run locally

From the repository root, use [uv](https://docs.astral.sh/uv/) with Python 3.12+:

```sh
uv sync --locked
uv run python -m woertle.app
```

Open <http://localhost:8080>. The app creates its SQLite database and tables
automatically. Words and assets are bundled; no external service is needed.

Optional environment variables (or a `.env` file in the repository root):

- `DATABASE` — writable SQLite path, default `data/words.db`.
- `WORD_LIST_PATH` — UTF-8 file of extra guesses, one five-letter word per line.
  This does not change the daily answers.

## Run with Docker

```sh
docker build -t woertle .
docker run --rm -p 8080:8080 -v woertle-data:/app/data woertle
```

Gunicorn serves the app on port 8080. The named volume preserves progress across
restarts. If using a bind mount instead, make it writable by UID 10001.
`GET /health` is the container health check.

## Development

Node.js 22 is only needed for JavaScript tests.

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m unittest discover -s tests
node --test tests/*.test.mjs
```

## License and word source

The application is licensed under MIT. `woertle/data/guesses.csv` is based on
[enz/german-wordlist](https://github.com/enz/german-wordlist/tree/1071d87d9535b57b80ec076c699f2578a28ee9dc)
([CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)), filtered to
five-letter words, normalized and manually edited.
