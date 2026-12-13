#!/bin/bash
# Double-click in Finder to read a webpage and save its text locally.
cd "$(dirname "$0")" || exit 1
printf 'Paste a webpage URL and press Return.\n> '
# Without IFS=, read drops spaces accidentally copied around the address.
read -r url || exit 1
case "$url" in
    https://*|http://*) ;;
    *) printf 'Copy the whole address from your browser, starting with https://, and try again.\n' >&2; exit 1 ;;
esac
./deadhead --auto --save -- "$url"
