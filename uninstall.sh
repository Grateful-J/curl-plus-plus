#!/usr/bin/env bash
# Run only as a file inside the downloaded folder. Piped into a shell, the script
# would otherwise trust whatever files happen to be in the current directory.
case "${0##*/}" in
    uninstall.sh) ;;
    *) echo 'Download the whole deadhead folder, then run ./uninstall.sh inside it.' >&2; exit 1 ;;
esac
set -eu
exec bash "$(dirname -- "$0")/install.sh" --uninstall "$@"
