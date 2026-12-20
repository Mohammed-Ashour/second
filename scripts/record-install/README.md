# Recording the install GIF

`docs/media/install.gif` is a real run of the README's one-line installer on a fresh Debian container (no uv,
no Python, no Stockfish), recorded with asciinema and rendered with [agg](https://github.com/asciinema/agg).

```bash
cd scripts/record-install
podman build -t second-install-demo .
mkdir -p out && chmod 777 out
podman run --rm -t -v "$PWD":/demo:Z second-install-demo \
  asciinema rec -q --cols 104 --rows 34 -c /demo/demo.sh /demo/out/install.cast
agg --theme "1a1714,efe6d8,231f1b,ef7a7f,9fd18e,e0a458,8db4dc,c9a0dc,8fc7c0,efe6d8" \
  --font-size 18 --idle-time-limit 2 --last-frame-duration 4 --fps-cap 15 out/install.cast out/install.gif
```

While the repository is private, the container needs read access to it: pass `-e GH_TOKEN="$(gh auth token)"`
and run `/demo/auth.sh` before `asciinema rec` (`sh -c '/demo/auth.sh && asciinema rec ...'`). `auth.sh` gives
only `raw.githubusercontent.com` and `github.com` the token, inside the container; it never appears in the
recording, and the container is deleted afterwards (`--rm`). Once the repository is public, skip both.
