#!/bin/bash
set -Eeuo pipefail

if [ "$#" -lt 3 ]; then
    echo "Usage: $0 ROOT_DIR MAIN_ROOT_DIR KERNEL_DIR [COMMAND...]" >&2
    exit 1
fi

DDIR=$(realpath "$1")
ROOT_DIR="$2"
KPATH="$3"
shift 3

if [ -z "${DDIR}" ]; then
    echo "No root directory specified!"
    exit 1
fi
if [ -z "${ROOT_DIR}" ]; then
    echo "No main directory specified!"
    exit 1
fi
KV=$(make -C "${KPATH}/" --silent kernelversion)

MOUNTED=()
cleanup() {
    set +e
    for mount_point in "${MOUNTED[@]}"; do
        umount "${mount_point}" >/dev/null 2>&1 || \
            umount -l "${mount_point}" >/dev/null 2>&1
    done
}
trap cleanup EXIT HUP INT TERM

mount_roots() {
    mkdir -p "$1"
    mount --bind "$2" "$1"
    MOUNTED=("$1" "${MOUNTED[@]}")
}

# copy custom patches to the chroot environment
mkdir -p "${DDIR}/etc/portage/patches"
if [ -d "${ROOT_DIR}/patch/os_custom" ] && [ -n "$(ls -A "${ROOT_DIR}/patch/os_custom/")" ]; then
    cp -R "${ROOT_DIR}"/patch/os_custom/* "${DDIR}/etc/portage/patches/"
fi

mkdir -p "${DDIR}/usr/src/linux-${KV}"
mount_roots "${DDIR}/usr/src/linux-${KV}" "${KPATH}"
mount_roots "${DDIR}/usr/portage/andreil" "${ROOT_DIR}/files/portage/andreil"
mount_roots "${DDIR}/dev" "/dev"
mount_roots "${DDIR}/dev/shm" "/dev/shm"
mount_roots "${DDIR}/dev/pts" "/dev/pts"
mount_roots "${DDIR}/sys" "/sys"
mount_roots "${DDIR}/proc" "/proc"
mkdir -p "${DDIR}/var/tmp"
mount -t tmpfs tmpfs "${DDIR}/var/tmp/"
MOUNTED=("${DDIR}/var/tmp" "${MOUNTED[@]}")

if [ "$#" -eq 0 ] || [ -z "$*" ]; then
    chroot "${DDIR}" /bin/bash -i
else
    chroot "${DDIR}" /bin/bash -c "$*"
fi
