# Second — Playwright e2e tests

End-to-end tests for the Second chess coach (FastAPI + vanilla JS SPA). They boot the
real server as a subprocess on a random free port with a throwaway `SECOND_DATA_DIR`
and a fake `pi` (`SECOND_PI`), then drive the UI in Chromium with Playwright.

## Run

```sh
uv run --locked pytest -q -m e2e tests/e2e
```

Browser selection: `PLAYWRIGHT_CHROMIUM` if set, else `/usr/bin/chromium` if present,
else Playwright's bundled Chromium. If no system Chromium is installed, install the
bundled one first:

```sh
uv run playwright install chromium
```

## Skip in the normal run

The ordinary `uv run pytest -q` run excludes this folder via `addopts = "-m 'not e2e'"`
in `pyproject.toml`, and each test module has a module-level
`pytest.importorskip("playwright")` so environments without playwright skip cleanly.

## Conventions

- Each test gets a fresh browser context (fresh localStorage), a page with console
  and page errors captured, and fails on any error outside a small allow-list
  (favicon 404s and aborted navigation requests).
- `tests/e2e/conftest.py` starts the server; `tests/e2e/_support.py` holds the
  subprocess/HTTP helpers and the fake `pi` script.
- Nothing touches the real data dir or port 8765.
