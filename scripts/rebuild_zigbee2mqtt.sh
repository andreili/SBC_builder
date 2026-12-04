#!/usr/bin/env bash
set -Eeuo pipefail

OVERLAY_DIR="/var/db/repos/inode64-overlay"
PACKAGE_DIR="${OVERLAY_DIR}/app-misc/zigbee2mqtt"
PORTAGE_TMPDIR="/var/tmp/portage/app-misc"

if [[ ! -d "${PACKAGE_DIR}" ]]; then
    echo "Package directory not found: ${PACKAGE_DIR}" >&2
    exit 1
fi

mapfile -t EBUILDS < <(
    find "${PACKAGE_DIR}" -maxdepth 1 -type f -name 'zigbee2mqtt-*.ebuild' -print |
        sort -V
)

if (( ${#EBUILDS[@]} == 0 )); then
    echo "No zigbee2mqtt ebuilds found in ${PACKAGE_DIR}" >&2
    exit 1
fi

EBUILD_FILE="${EBUILDS[${#EBUILDS[@]}-1]}"
PF="$(basename "${EBUILD_FILE%.ebuild}")"
P="$(sed -E 's/-r[0-9]+$//' <<< "${PF}")"
BUILD_DIR="${PORTAGE_TMPDIR}/${PF}/work/${P}"
TYPESCRIPT_DIR="${BUILD_DIR}/node_modules/@typescript"
SOURCE_LINK="typescript-linux-x64"
TARGET_LINK="typescript-linux-arm64"

if [[ ! -d "${TYPESCRIPT_DIR}" ]]; then
    echo "Build directory not found: ${TYPESCRIPT_DIR}" >&2
    exit 1
fi

if [[ ! -e "${TYPESCRIPT_DIR}/${SOURCE_LINK}" ]]; then
    echo "Link source not found: ${TYPESCRIPT_DIR}/${SOURCE_LINK}" >&2
    exit 1
fi

if [[ -L "${TYPESCRIPT_DIR}/${TARGET_LINK}" ]]; then
    if [[ "$(readlink "${TYPESCRIPT_DIR}/${TARGET_LINK}")" != "${SOURCE_LINK}" ]]; then
        echo "Unexpected existing symlink: ${TYPESCRIPT_DIR}/${TARGET_LINK}" >&2
        exit 1
    fi
elif [[ -e "${TYPESCRIPT_DIR}/${TARGET_LINK}" ]]; then
    echo "Refusing to overwrite existing path: ${TYPESCRIPT_DIR}/${TARGET_LINK}" >&2
    exit 1
else
    ln -s "${SOURCE_LINK}" "${TYPESCRIPT_DIR}/${TARGET_LINK}"
fi

printf 'Rebuilding %s from %s\n' "${PF}" "${EBUILD_FILE}"
for phase in compile install package qmerge clean; do
    printf 'Running ebuild %s\n' "${phase}"
    ebuild "${EBUILD_FILE}" "${phase}"
done
