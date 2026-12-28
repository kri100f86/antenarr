#!/bin/sh
# Creates an unprivileged Debian container on a Proxmox VE host and installs Antenarr in it.
# Run on the Proxmox host, as root, from a copy of this repository:
#
#   ./proxmox-lxc.sh                 new container with the defaults
#   CTID=150 IP=192.168.1.50/24 GATEWAY=192.168.1.1 ./proxmox-lxc.sh
#   ./proxmox-lxc.sh update 150      copy the current code into an existing Antenarr container
#
# Variables: CTID, STORAGE, TEMPLATE_STORAGE (local), BRIDGE (vmbr0), IP (dhcp),
# GATEWAY, CT_HOSTNAME (antenarr), CORES (1), MEMORY (512, in MB), DISK (4, in GB).
set -eu

src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

fail() { echo "proxmox-lxc: $*" >&2; exit 1; }

archive=
created=
finish() {
    status=$?
    [ -z "$archive" ] || rm -f "$archive"
    if [ "$status" -ne 0 ] && [ -n "$created" ]; then
        echo "proxmox-lxc: container $created was created but the installation did not finish." >&2
        echo "proxmox-lxc: remove it with: pct stop $created; pct destroy $created" >&2
    fi
}
trap finish EXIT

copy_and_install() {
    archive=$(mktemp)
    tar -C "$src" --exclude=__pycache__ -czf "$archive" antenarr install.sh antenarr.service
    # a directory made for this run, so nothing that was in the container before gets removed
    dir=$(pct exec "$1" -- mktemp -d /root/antenarr-install.XXXXXX)
    pct push "$1" "$archive" "$dir/antenarr.tar.gz"
    pct exec "$1" -- sh -c 'set -e
        trap "cd /; rm -rf -- \"$1\"" EXIT
        cd "$1"
        tar -xzf antenarr.tar.gz --no-same-owner
        sh install.sh' sh "$dir"
}

command -v pct >/dev/null 2>&1 || fail "pct not found: run this on a Proxmox VE host"
[ "$(id -u)" -eq 0 ] || fail "run this as root"
[ -f "$src/install.sh" ] && [ -d "$src/antenarr" ] || fail "run this from a copy of the Antenarr repository"

if [ "${1:-}" = update ]; then
    ctid=${2:-}
    [ -n "$ctid" ] || fail "which container? usage: $0 update CTID"
    pct exec "$ctid" -- test -d /opt/antenarr || fail "container $ctid is not running or has no Antenarr in it"
    copy_and_install "$ctid"
    exit 0
fi
[ -z "${1:-}" ] || fail "unknown argument: $1 (use no argument, or: update CTID)"

ctid=${CTID:-$(pvesh get /cluster/nextid)}
case $ctid in ''|*[!0-9]*) fail "CTID must be a number";; esac
if pct status "$ctid" >/dev/null 2>&1 || qm status "$ctid" >/dev/null 2>&1; then
    fail "ID $ctid is already taken; choose another CTID"
fi

storage=${STORAGE:-}
if [ -z "$storage" ]; then
    storages=$(pvesm status --content rootdir | awk 'NR > 1 && $3 == "active" {print $1}')
    for name in local-lvm local-zfs $storages; do
        if printf '%s\n' "$storages" | grep -qx "$name"; then storage=$name; break; fi
    done
fi
[ -n "$storage" ] || fail "no storage for containers found; set STORAGE"

bridge=${BRIDGE:-vmbr0}
ip=${IP:-dhcp}
net="name=eth0,bridge=$bridge,ip=$ip"
case $ip in
    dhcp) ;;
    */*) [ -z "${GATEWAY:-}" ] || net="$net,gw=$GATEWAY" ;;
    *) fail "IP must be dhcp or ADDRESS/PREFIX, for example 192.168.1.50/24" ;;
esac

template_storage=${TEMPLATE_STORAGE:-local}
pveam update >/dev/null 2>&1 || echo "Could not refresh the template list, using the one on this host."
arch=$(dpkg --print-architecture)
template=$(pveam available --section system \
    | awk -v end="_$arch.tar" '$2 ~ /^debian-[0-9]+-standard_/ && index($2, end) {print $2}' | sort -V | tail -n 1)
[ -n "$template" ] || fail "no Debian template for $arch is available"
if ! pveam list "$template_storage" | grep -qF "vztmpl/$template "; then
    pveam download "$template_storage" "$template"
fi

# nesting: systemd in Debian 13 needs it, without it /tmp and other mounts fail in the container
echo "Creating container $ctid on storage $storage..."
pct create "$ctid" "$template_storage:vztmpl/$template" \
    --hostname "${CT_HOSTNAME:-antenarr}" \
    --unprivileged 1 --features nesting=1 \
    --cores "${CORES:-1}" --memory "${MEMORY:-512}" --swap 256 \
    --rootfs "$storage:${DISK:-4}" \
    --net0 "$net" \
    --timezone host --onboot 1 \
    --description "Antenarr"
created=$ctid
pct start "$ctid"

echo "Waiting for the network..."
tries=0
until pct exec "$ctid" -- getent hosts deb.debian.org >/dev/null 2>&1; do
    tries=$((tries + 1))
    [ "$tries" -lt 45 ] || fail "container $ctid has no network. Check BRIDGE, IP and GATEWAY."
    sleep 2
done

copy_and_install "$ctid"
echo "Done. Container $ctid; open a shell in it with: pct enter $ctid"
