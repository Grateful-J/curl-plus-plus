#!/usr/bin/env bash
# Install a standalone copy and completion scripts without changing shell profiles.
# Run only as a file inside the downloaded folder. Piped into a shell, the script
# would otherwise trust whatever files happen to be in the current directory.
case "${0##*/}" in
    install.sh) [ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@" ;;
    *) echo 'Download the whole deadhead folder, then run ./install.sh inside it.' >&2; exit 1 ;;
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

commands=(deadhead curl++)
paths=()
for name in "${commands[@]}"; do
    paths+=("bin/$name" "share/bash-completion/completions/$name" "share/zsh/site-functions/_$name")
done
# Keep the original manifest path so upgrades verify existing curl++ files.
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
    if [[ ! -f $manifest ]]; then
        echo "deadhead is not installed in $prefix. Nothing was removed."
        exit 0
    fi
    for path in "${paths[@]}"; do rm -f "$prefix/$path"; done
    rm -f "$manifest"
    echo "Removed deadhead from $prefix. Saved pages are unchanged."
    exit 0
fi

if [[ $(id -u) == 0 && -n ${SUDO_USER:-} && $prefix == "$HOME/.local" ]]; then
    echo 'Run ./install.sh again without sudo. Nothing was installed.' >&2
    exit 1
fi
if ! python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
    echo 'Nothing was installed. Deadhead needs Python 3.9 or newer.' >&2
    if [[ $OSTYPE == darwin* ]]; then
        echo "If macOS offered to install developer tools, choose Install and wait for it to finish." >&2
    else
        echo 'On Ubuntu or Debian, run: sudo apt install python3' >&2
    fi
    echo 'Then run ./install.sh again.' >&2
    exit 1
fi
if ! python3 -I "$root/curlpp.py" --doctor; then
    echo 'Nothing was installed. Install the item marked MISSING, then run ./install.sh again.' >&2
    [[ $OSTYPE == darwin* ]] || echo 'On Ubuntu or Debian, run: sudo apt install curl' >&2
    exit 1
fi
mkdir -p "$(dirname "$manifest")"
# Stage on the destination disk so each move replaces a file in one step.
stage=$(mktemp -d "$(dirname "$manifest")/stage.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
for path in "${paths[@]}"; do
    mkdir -p "$stage/$(dirname "$path")" "$prefix/$(dirname "$path")"
done
for name in "${commands[@]}"; do
    install -m 755 "$root/curlpp.py" "$stage/bin/$name"
    python3 -I "$stage/bin/$name" --completion bash > "$stage/share/bash-completion/completions/$name"
    python3 -I "$stage/bin/$name" --completion zsh > "$stage/share/zsh/site-functions/_$name"
done
for path in "${paths[@]}"; do
    echo "$(cksum < "$stage/$path") $path" >> "$stage/install.cksum"
done
# Record old and new checksums first, so an interrupted run can be repeated or removed.
cp "$stage/install.cksum" "$stage/pending"
if [[ -f $manifest ]]; then cat "$manifest" >> "$stage/pending"; fi
mv -f "$stage/pending" "$manifest"
for path in "${paths[@]}"; do mv -f "$stage/$path" "$prefix/$path"; done
mv -f "$stage/install.cksum" "$manifest"
echo "Installed $prefix/bin/deadhead, the curl++ alias, and Bash and Zsh completions."
case ":${PATH}:" in
    *:"$prefix/bin":*) echo "Try it: deadhead 'https://example.com/'"; exit 0 ;;
esac

# The command is not on PATH yet. Show the exact next step, but let the user run it.
# Add the folder last so nothing in it can replace a system command.
profile=
case "${SHELL:-}" in
    */zsh) profile=.zshrc ;;
    */bash) if [[ $OSTYPE == darwin* ]]; then profile=.bash_profile; else profile=.bashrc; fi ;;
esac
if [[ -n $profile && $prefix == "$HOME/.local" ]]; then
    echo
    echo 'One step left. Copy this line, paste it here, and press Return:'
    echo
    echo "    echo 'export PATH=\"\$PATH:\$HOME/.local/bin\"' >> ~/$profile"
    echo
    echo "Then open a new terminal window and try: deadhead 'https://example.com/'"
else
    # shellcheck disable=SC2016 # Print $PATH literally.
    printf 'To finish, add this line to your shell profile: export PATH="$PATH":%q\n' "$prefix/bin"
fi
