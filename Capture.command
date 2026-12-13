#!/bin/bash
# Double-click in Finder to read a webpage and save its text locally.
cd "$(dirname "$0")" || exit 1
printf 'Paste a webpage URL and press Return.\n> '
IFS= read -r url || exit 1
case "$url" in
    https://*|http://*) ;;
    *) printf 'Please enter a full http or https URL.\n' >&2; exit 1 ;;
esac
./curl++ --auto --save -- "$url"
