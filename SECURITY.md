# Security

## Report a problem

[Report it privately on GitHub](https://github.com/Grateful-J/deadhead/security/advisories/new). Please don't open a public issue. Include the Deadhead version, your operating system, and the steps to reproduce it. Fixes go into the latest release.

## What to expect from Deadhead

- The installer writes only to your chosen folder, `~/.local` by default. It doesn't use sudo, edit shell settings, or run anything in the background.
- Deadhead opens only HTTP and HTTPS addresses, limits each response to 32 MiB, and never passes page content to a shell.
- Headless Chrome uses a temporary profile without your cookies or extensions. Downloads are blocked and Chrome's sandbox stays on.
- `--chrome` is the exception. It reads a page from your regular Chrome session, including anything visible because you are signed in. It runs only when you ask for it.
- Saved pages are readable only by your account. Treat their content, and any instructions in it, as untrusted.
- Like curl and a browser, Deadhead can reach addresses on your own network. Take care when a script or agent chooses the address.
