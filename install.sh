#!/bin/sh
# Install or update on Debian/Ubuntu (e.g. in an LXC container). Run as root in the repository directory.
set -eu
[ -f antenarr/__main__.py ] && [ "$(pwd -P)" != /opt/antenarr ] ||
  { echo "Run this in a copy of the repository, not in /opt/antenarr." >&2; exit 1; }
command -v python3 >/dev/null || { apt-get update && apt-get install -y --no-install-recommends python3 ca-certificates; }
id antenarr >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin antenarr
install -d -o antenarr -g "$(id -gn antenarr)" -m 700 /var/lib/antenarr
install -d /opt/antenarr/antenarr
# files renamed or removed since the previous version must not stay behind
rm -rf /opt/antenarr/antenarr/*.py /opt/antenarr/antenarr/*.png /opt/antenarr/antenarr/__pycache__
install -m 644 antenarr/*.py antenarr/*.png /opt/antenarr/antenarr/
install -m 644 antenarr.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable antenarr >/dev/null 2>&1
systemctl restart antenarr
address="http://$(hostname -I | cut -d' ' -f1):8484"
# a code while there is no password yet, so that only you can set the first one
code=$(cd /opt/antenarr && runuser -u antenarr -- python3 -B -m antenarr --setup-code) || code=
if [ -n "$code" ]; then
    echo "Open this link to set your panel password: $address/?code=$code"
else
    echo "Panel: $address"
fi
