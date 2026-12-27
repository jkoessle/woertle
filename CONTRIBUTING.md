# Contributing to Wörtle

For a bug, describe the browser, version or commit, steps and expected result in an [issue](https://github.com/jkoessle/woertle/issues). Use a made-up puzzle, not today’s answer or a player’s cookie. [Report vulnerabilities privately](SECURITY.md).

Start a focused branch from `main`. Follow the [local setup](README.md#run-locally), use a disposable `DATABASE`, and install Node.js 22 with npm for the browser and JavaScript checks. From the repository root:

```sh
uv sync --locked
npm ci
npx playwright install chromium
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m unittest discover -s tests
node --test tests/*.test.mjs
npm run test:browser
```

On Linux, `npx playwright install --with-deps chromium` also installs required system libraries and may need administrator privileges. Node and Playwright are development tools, not runtime dependencies.

- Add a regression case for changed behavior. Keep the Berlin day, duplicate-letter scoring and resumed boards consistent across workers and tabs.
- Write player-facing copy in German and developer documentation in English. Follow the [word editing guide](docs/wordlists.md) for catalog changes.
- For UI changes, play on a narrow screen and with the keyboard alone. Check focus when dialogs close, feedback without color, reduced motion and error recovery. Browser checks include axe, not a human screen-reader review.
- For packaging or storage changes, follow the [container quick start](README.md#run-with-docker), play a turn and restart with the same volume. Check `/health` and reload the board in the same browser.

In the pull request, explain the player or operator impact, checks run, and any migration or rollback concerns. Include screenshots of visible changes using test data. Keep lockfiles in sync with dependency changes. Review dependency proposals like other changes; check CI results before merging.
