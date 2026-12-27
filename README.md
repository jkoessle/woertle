# Wörtle

[![CI](https://github.com/jkoessle/woertle/actions/workflows/ci.yml/badge.svg)](https://github.com/jkoessle/woertle/actions/workflows/ci.yml)
[![Version 0.1.0](https://img.shields.io/badge/version-0.1.0-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Wörtle is a daily German word puzzle with a dictionary at the finish. Win or lose, you get the noun’s article, plural where applicable, a definition and an example sentence in German. Share your grid without giving away the word.

<p>
  <img src="docs/images/desktop.png" width="65%" alt="Desktop game with three scored guesses and the German keyboard">
  <img src="docs/images/mobile.png" width="30%" alt="Mobile dark mode showing the dictionary entry after a win">
</p>

## How to play

- Guess a five-letter word in six tries. Ä, Ö, Ü and ß each take one tile.
- A tile tells you whether the letter is in place, belongs elsewhere or has no matches left. Exact matches count first, so a second copy needs a second match.
- Everyone on the same server plays the same word until midnight in Berlin. You can install Wörtle in supported browsers, but playing requires a connection.

No account is needed. A cookie links this browser to today’s guesses until Berlin midnight. The first game request of the new day clears yesterday’s boards. Results, streaks and display preferences stay in your browser. The server uses short-lived [per-address counters](docs/configuration.md#request-limits) to limit abuse.

## Run locally

From the repository root with [uv](https://docs.astral.sh/uv/) and Python 3.12+:

```sh
uv sync --locked
uv run --locked python -m woertle.app
```

Open <http://localhost:8080>. The development server creates `data/words.db` automatically. Words and fonts are bundled; no API key or external database is needed. To change the defaults, copy [.env.example](.env.example) to `.env` before starting.

## Run with Docker

```sh
docker build -t woertle .
docker run --rm -p 127.0.0.1:8080:8080 -v woertle-data:/app/data woertle
```

Visit the same address. Gunicorn serves the game and Docker probes `/health`. Reuse the named volume across restarts. A bind mount must be writable by UID 10001, including the directory itself. Use `--env-file .env` before the image name for custom settings; paths must exist **inside** the container.

## Maintainer guides

- [Contribute and run checks](CONTRIBUTING.md) · [Report a vulnerability privately](SECURITY.md)
- [Architecture and storage](docs/architecture.md) · [HTTP API](docs/api.md)
- [Configuration and HTTPS](docs/configuration.md) · [Backup, restore and release](docs/operations.md)
- [Edit the dictionary and guess list](docs/wordlists.md)

## License and credits

Wörtle application code is [MIT licensed](LICENSE). The guess list adapts [enz/german-wordlist](https://github.com/enz/german-wordlist/tree/1071d87d9535b57b80ec076c699f2578a28ee9dc) (CC0 1.0). DM Sans is bundled under the [SIL Open Font License 1.1](woertle/static/fonts/dm-sans-LICENSE). See [word sources](docs/wordlists.md#sources-and-rights) before reusing dictionary material.
