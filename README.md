# curl++

Read a webpage in the terminal. Paste a URL, pipe the text into another command, or save a local copy for an agent. The default command runs headlessly.

```sh
./curl++ 'https://example.com/'
./curl++ 'https://example.com/' | less
./curl++ --save 'https://example.com/'
./curl++ --offline 'https://example.com/'
```

Run `./curl++` without arguments to get a paste prompt in a terminal. On macOS, double-clicking `Capture.command` prompts for a URL and runs the same headless command with `--save`.

## Setup

Use Python 3.9+ and curl. There are no Python packages to install. For JavaScript rendering, install Chrome or Chromium. The CLI checks the standard macOS Google Chrome location and the commands `google-chrome` and `chromium`. You can set `CHROME_BIN` to another Chrome or Chromium executable.

The executable `curl++` points to the standalone `curlpp.py`. You can also run `python3 /path/to/curlpp.py 'https://example.com/'`.

## Choose how to read a page

| Command option | Behavior |
| --- | --- |
| Default or `--auto` | Try curl, then headless Chrome for HTTP 401 or 403, common challenge or login pages, empty pages, JavaScript prompts, and some connection errors. |
| `--headless` | Skip curl and render in a temporary Chrome profile. Useful when curl returns partial HTML. |
| `--curl` | Use curl only. No browser process. |
| `--offline` | Read the last local copy saved for this exact input and format. No network or browser. |
| `--chrome` | On macOS only, use regular, visible Google Chrome. Read the matching tab or open the URL in a new tab. |

Headless mode does not use your regular browser profile. If the site also denies headless Chrome, the command reports an error. It never opens a visible browser automatically. An HTTP 429 stops the request. Network permissions still apply. Detection of challenge pages is best effort.

## Output

The default is readable text on stdout. Status messages and errors go to stderr. Failures return a nonzero exit status.

```sh
./curl++ --headless 'https://example.com/' | grep -i 'example'
./curl++ --html 'https://example.com/' -o page.html
./curl++ --json 'https://example.com/' -o page.json
./curl++ --links 'https://example.com/'
./curl++ page.html
printf '<h1>Local example</h1>' | ./curl++ -
```

- `--html` prints the decoded source from curl or the serialized document from Chrome. Use `--headless --html` to request the rendered document directly.
- `--json` prints the URL, retrieval method, title, text and HTTP(S) links.
- `--links` prints one HTTP(S) URL and label per line, separated by a tab.
- `-o FILE` writes the result to a chosen path instead of stdout. It replaces an existing file after a successful read.
- `--save` prints the result and stores a copy in `./captures/` under the working directory. The filename includes the hostname and a hash of the input. A successful save replaces the previous copy for this input and format. Use the same working directory, URL and format with `--offline`. Saved copies are snapshots and never refresh on their own.
- The input limit is 32 MiB, including resources in a Chrome archive. Use `--timeout 90` to increase the default 45 seconds per external command.

You can also read HTML, Chrome MHTML archives, text files and PDFs locally. PDF text extraction requires `pdftotext`. Some pages need scrolling or interaction to load more content. The text reader may include hidden text or miss separate frames, visual content or dynamically loaded sections.

## When only your regular Chrome session can see a page

On a Mac, a one-time local capture can give an offline agent access to text you can already view. Run the first command yourself for a trusted URL. The agent can then run the second command from the same directory.

```sh
./curl++ --chrome --save 'https://example.com/'
./curl++ --offline 'https://example.com/'
```

Only `--chrome` uses the regular browser. It uses AppleScript to ask Chrome to save a temporary single-file archive, then extracts the main document and removes the archive. macOS may prompt for Automation access. Chrome must be showing the exact URL in a regular window. If the tool opens a new tab, it leaves that tab open. If Chrome redirects, copy the final address and try again. No extension or cookie export is needed.

Review snapshots before sharing them. They can contain signed-in information. Treat webpage text as untrusted input when using it with an agent.

## Tests and license

Run `python3 -m unittest -v` for the offline test suite. The software is distributed under the [MIT license](LICENSE).
