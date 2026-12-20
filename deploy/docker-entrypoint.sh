#!/bin/sh
# Run Second as the unprivileged `app` user.
#
# - Started as root (the default): make /data writable by `app` if it isn't
#   (a bind mount is usually owned by the host user), then drop privileges.
# - Started as non-root (`docker run --user ...`): run the command as-is and
#   leave /data alone, since the caller chose the uid.
set -eu

if [ "$(id -u)" -eq 0 ]; then
    if ! setpriv --reuid=app --regid=app --init-groups test -w /data; then
        chown -R app:app /data
    fi
    exec setpriv --reuid=app --regid=app --init-groups "$@"
fi

exec "$@"
