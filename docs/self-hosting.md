# Self-hosting

## Where things live

| | Default | Override |
|---|---|---|
| Data (database, teacher chats, downloaded Stockfish) | `~/.local/share/second` on Linux, `~/Library/Application Support/Second` on macOS | `SECOND_DATA_DIR`, or `second serve --data-dir` |
| Database | `<data dir>/coach.db` | `SECOND_DB` (the older `COACH_DB` still works) |
| Stockfish | the path in Settings, then `<data dir>/bin/stockfish`, then `bin/stockfish` in an older git checkout, then `stockfish` on your `PATH` | Settings → Analysis engine |
| pi | `pi` on your `PATH` | `SECOND_PI`, or Settings → Teacher |

Running from a git checkout that already has a `data/coach.db` keeps using it, so older installs carry on
as before.

## Backups and moving to a new machine

```bash
second backup [PATH]        # default: ./second-backup-YYYY-MM-DD.tar.gz
second restore FILE [--force]
```

`second backup` saves a snapshot of the database and your teacher chats into a `.tar.gz`. The database is
copied with SQLite's online backup, so it is safe to run while Second is serving. Pass a file or directory to
choose where the archive goes; otherwise it is written to the current directory.

`second restore FILE` unpacks a backup into the data directory. It refuses to replace an existing database
unless you add `--force`; with `--force`, the old database is kept beside it as `coach.db.bak-<time>` (and the
old teacher folder as `teacher.bak-<time>` when the archive has teacher chats). Restart Second if it is
running.

pi logins in `~/.pi/agent` are not in the backup. On the new machine, sign in again with
`second setup teacher`. Both commands also accept `--data-dir` if your data lives somewhere other than the
default.

## Running it permanently

```bash
second service install     # Linux: systemd user service. macOS: launchd agent
second service uninstall
```

On Linux, logs are in `journalctl --user -u second -f`. Run `loginctl enable-linger "$USER"` to keep it
running while you're logged out. [`deploy/second.service`](../deploy/second.service) is a template if
you'd rather install the unit yourself.

If you used the old `pawn-coach` unit, switch it off first:
`systemctl --user disable --now pawn-coach`.

## Docker

```bash
docker compose up -d   # http://127.0.0.1:8765, data kept in ./data
```

The image runs as a non-root user, includes Stockfish and keeps its data in `/data`. For the teacher,
build with `WITH_TEACHER: "1"` (adds Node and pi) and mount your pi login. Both are already written in
[`compose.yaml`](../compose.yaml) as comments.

## Sharing it on your tailnet

The app has **no login**, so don't expose it to the internet. [Tailscale Serve](https://tailscale.com/kb/1312/serve)
makes it available to your own devices only, over HTTPS:

```bash
tailscale serve --bg --https=8443 http://127.0.0.1:8765
# -> https://<machine>.<tailnet>.ts.net:8443
tailscale serve --https=8443 off   # to stop
```

Don't use `tailscale funnel` for this: that makes it public.

## Settings

| Setting | Default | Notes |
|---|---|---|
| Theme | Study | **Study** (warm ink on dark paper, walnut board), **Study Light** (cream paper), **Mocha** (cool dark), **Frappé** (softer dark), **Everforest** (warm greens, less blue light, for late nights), **Latte** (light, for daytime) or **Auto** (Study Light or Study, following your system). Each has its own board colours. Saved per browser |
| Depth | 14 | Stockfish depth per position. 12 is quick, 18+ is slow but sharper |
| Parallel workers | half your cores, max 4 | Stockfish processes analysing games at once (restart to apply) |
| Threads / hash per worker | 1 / 32 MB | |
| Analyse only first N plies | 0 (whole game) | 40 analyses just the openings, much faster |
| Auto-sync every | 6 hours | 0 turns it off |
| Lichess API token | none | Optional, for faster Lichess downloads. Create one with no scopes |
| Teacher model, thinking, answers per day | picked automatically, low, 150 | See [The teacher](teacher.md). The model can also be switched in the panel |
| Drill queue | your last 30 games | Older one-off mistakes are archived. Switch it on the Puzzles page ("Include them") |

Resource use: Pawn takes about 9 ms per position on one core. Stockfish evaluations are cached per
position and shared across games, so openings you repeat are only analysed once. The database grows by
roughly 35 KB per analysed game (178 games ≈ 6 MB). The app uses about 250 MB of RAM when idle
and peaked around 650 MB while analysing with 4 workers. Stockfish processes exit when there
is nothing to analyse.

