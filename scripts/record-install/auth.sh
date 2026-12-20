#!/bin/sh
# Private-repo access for the recording only. Never shown on screen; gone with the container.
set -eu
printf 'machine raw.githubusercontent.com login x-access-token password %s\n' "$GH_TOKEN" > ~/.netrc
chmod 600 ~/.netrc
echo "netrc-optional" > ~/.curlrc
git config --global url."https://x-access-token:${GH_TOKEN}@github.com/".insteadOf "https://github.com/"
unset GH_TOKEN
