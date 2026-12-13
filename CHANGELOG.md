# Changelog

## 0.3.0

- Rename curl++ to Deadhead. Use `deadhead` for the CLI, `grateful-j/tap/deadhead` for Homebrew, and `deadhead` for the Python distribution.
- Keep the `curl++` command, Bash and Zsh completions for both names, and existing saved snapshots.

## 0.2.0

- Use `curl++ --search 'query'` to read a Brave Search results page in any output format. Blocked queries stay with the original provider unless you choose another one.
- Try headless Chrome once when Google or DuckDuckGo returns a JavaScript placeholder. Report recognized human checks and Google consent redirects as errors so they do not replace a saved page.
- Keep valid results for searches such as `404 page design` and `login`.
- Preserve a link's label when an unlabeled image links to the same URL.

## 0.1.1

Security fixes and a simpler install. Everyone should update.

- Block downloads in headless Chrome. A page could previously save a file to `~/Downloads` without asking.
- Stop responses that expand past 32 MiB when decompressed.
- Remove terminal control codes from text, links, and JSON sent to a file or pipe.
- Run the installer only from its own folder, and keep installed files writable only by their owner.
- Refuse `sudo` for a personal install. Let an interrupted install be repeated or removed.
- Print the exact step that puts curl++ on PATH, and explain how to get missing tools.
- Add a beginner's install guide and a private way to report security problems.

## 0.1.0

First public release for macOS and Linux.

- Read a URL with curl and fall back to headless Chrome for JavaScript and some access errors.
- Print text, HTML, links, or JSON. Save a snapshot and read it offline.
- Import local files and optionally capture a regular Chrome tab on macOS.
- Install with Homebrew, pipx, or a per-user Bash script.
- Check dependencies with `curl++ --doctor` and enable Bash or Zsh completion.
