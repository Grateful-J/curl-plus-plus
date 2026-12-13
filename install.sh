#!/usr/bin/env bash
# Install a standalone copy and completion scripts without changing shell profiles.
# Run only as a file inside the downloaded folder. Piped into a shell, the script
# would otherwise trust whatever files happen to be in the current directory.
case "${0##*/}" in
    install.sh) [ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@" ;;
    *) echo 'Download the whole curl++ folder, then run ./install.sh inside it.' >&2; exit 1 ;;
esac
set -euo pipefail
# Other accounts must never be able to change files that this user's shell runs.
umask 022
root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
prefix=${PREFIX:-"$HOME/.local"}
remove=false
if [[ ${1:-} == --uninstall ]]; then remove=true; shift; fi
if [[ ${1:-} == --prefix && $# == 2 ]]; then prefix=$2; shift 2; fi
if [[ $# != 0 || $prefix != /* || $prefix == / ]]; then
    echo "Usage: $0 [--prefix /absolute/path]" >&2
    exit 2
fi

paths=(bin/curl++ share/bash-completion/completions/curl++ share/zsh/site-functions/_curl++)
manifest="$prefix/share/curl-plus-plus/install.cksum"
if [[ -L $manifest || ( -e $manifest && ! -f $manifest ) ]]; then
    echo "Unexpected installation manifest at $manifest" >&2
    exit 1
fi

# Preflight every destination before changing any of them.
for path in "${paths[@]}"; do
    target="$prefix/$path"
    if [[ -L $target || -e $target ]]; then
        if [[ -L $target || ! -f $target || ! -f $manifest ]] ||
            ! grep -Fxq "$(cksum < "$target") $path" "$manifest"; then
            echo "Refusing to change an unrelated or modified file: $target" >&2
            exit 1
        fi
    fi
done

if $remove; then
    for path in "${paths[@]}"; do rm -f "$prefix/$path"; done
    rm -f "$manifest"
    echo "Removed curl++ from $prefix. Saved pages are unchanged."
    exit 0
fi

if [[ $(id -u) == 0 && -n ${SUDO_USER:-} && $prefix == "$HOME/.local" ]]; then
    echo 'Run ./install.sh again without sudo. Nothing was installed.' >&2
    exit 1
fi
if ! python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
    echo 'Install Python 3.9 or newer and make python3 available on PATH.' >&2
    exit 1
fi
python3 -I "$root/curlpp.py" --doctor
mkdir -p "$(dirname "$manifest")"
# Stage on the destination disk so each move replaces a file in one step.
stage=$(mktemp -d "$(dirname "$manifest")/stage.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
for path in "${paths[@]}"; do
    mkdir -p "$stage/$(dirname "$path")" "$prefix/$(dirname "$path")"
done
install -m 755 "$root/curlpp.py" "$stage/${paths[0]}"
python3 -I "$root/curlpp.py" --completion bash > "$stage/${paths[1]}"
python3 -I "$root/curlpp.py" --completion zsh > "$stage/${paths[2]}"
for path in "${paths[@]}"; do
    echo "$(cksum < "$stage/$path") $path" >> "$stage/install.cksum"
done
# Record old and new checksums first, so an interrupted run can be repeated or removed.
cp "$stage/install.cksum" "$stage/pending"
if [[ -f $manifest ]]; then cat "$manifest" >> "$stage/pending"; fi
mv -f "$stage/pending" "$manifest"
for path in "${paths[@]}"; do mv -f "$stage/$path" "$prefix/$path"; done
mv -f "$stage/install.cksum" "$manifest"
echo "Installed $prefix/bin/curl++ and Bash and Zsh completions."
case ":${PATH}:" in
    *:"$prefix/bin":*) ;;
    *) printf 'Add the command to PATH with: export PATH=%q:"$PATH"\n' "$prefix/bin" ;;
esac
