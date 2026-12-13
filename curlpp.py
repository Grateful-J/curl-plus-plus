#!/usr/bin/env python3
"""Read a webpage in the terminal. Try curl, then headless Chrome."""
import argparse
from email.parser import BytesParser
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

__version__ = '0.3.0'
PROGRAM = 'curl++' if Path(sys.argv[0]).name == 'curl++' else 'deadhead'
LIMIT = 32 * 1024 * 1024
BLOCKED = re.compile(
    r'^(?:access (?:denied|restricted)|forbidden|(?:403|429)\b|just a moment|'
    r'request (?:blocked|rejected)|attention required|are you (?:a )?(?:human|robot)|'
    r'robot check|too many requests|verify (?:that )?you(?: are|.re) (?:a )?human|'
    r'captcha|pardon our interruption|please verify you|sorry, you have been blocked|'
    r'page not found|404\b|this site can.t be reached|your connection is not private|'
    r'powered and protected by|checking your browser|security check\b)', re.I,
)
BLOCK_TAGS = set('address article aside blockquote br caption dd div dl dt fieldset '
                 'figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr li main '
                 'nav ol p pre section summary table tr ul'.split())


def clean(text):
    return ' '.join(text.split())


def terminal_safe(text):
    # Strip control characters, including escape and C1 control codes.
    return re.sub(r'[\x00-\x08\x0b-\x1f\x7f-\x9f]', '', text)


def web_url(value):
    try:
        url = urlsplit(value)
        return url.scheme in ('http', 'https') and bool(url.hostname) and url.username is None
    except ValueError:
        return False


class Unavailable(ValueError):
    """The URL responded, but there was no usable page to display."""


def error_page_fields(source, title, text):
    """Catch search interstitials and exclude echoed queries from error checks."""
    url = urlsplit(source)
    host = (url.hostname or '').rstrip('.')
    path = url.path.rstrip('/')
    if re.fullmatch(r'(?:(?:www|consent|sorry)\.)?google\.(?:com|[a-z]{2}|(?:co|com)\.[a-z]{2})', host):
        if host.startswith('consent.'):
            raise ValueError('Google requires consent. Try another public source.')
        suffix = ' - Google Search'
        if path == '/search' and re.match(
                r"^If you['’]re having trouble accessing Google Search,", text):
            raise Unavailable('Google returned a JavaScript placeholder')
        blocked = path == '/sorry' or path.startswith('/sorry/') or re.match(
            r'^(?:About this page\s+)?Our systems have detected unusual traffic from your computer network',
            text)
    elif host == 'duckduckgo.com' or host.endswith('.duckduckgo.com'):
        suffix = ' at DuckDuckGo'
        if text == 'DuckDuckGo' and re.search(r'(?:^|&)q=', url.query):
            raise Unavailable('DuckDuckGo returned a JavaScript placeholder')
        blocked = ('Unfortunately, bots use DuckDuckGo too.' in text and
                   'complete the following challenge' in text)
    elif host == 'search.brave.com':
        suffix = ' - Brave Search'
        blocked = path == '/captcha' or title.lower() == 'pow captcha - brave search'
    else:
        return title, text
    if blocked:
        hint = ('Try another public source.' if host == 'search.brave.com' else
                'Try --search "query" with Brave Search or use another public source.')
        raise ValueError(f'{host} returned a human verification challenge. {hint}')
    query = clean(parse_qs(url.query).get('q', [''])[0])
    if query and title == query + suffix:
        # The same query can appear in both desktop and mobile search boxes.
        offset = 0
        while text.startswith(query + '\n', offset):
            offset += len(query) + 1
        return '', text[offset:]
    return title, text


class Page(HTMLParser):
    """Collect text in document order, keeping table cells and source links."""
    def __init__(self):
        super().__init__()
        self.lines, self.links = [], []
        self.title = self.base = ''
        self.parts, self.cells = [], None
        self.pre = False
        self.special = self.anchor = None
        self.buffer = []

    def flush(self):
        raw = ''.join(self.parts)
        self.parts.clear()
        if self.pre:
            self.lines.extend(raw.strip('\n').splitlines())
            return
        line = clean(raw)
        if line:
            self.lines.append(line)

    def cell(self):
        if self.cells is not None:
            self.cells.append(clean(''.join(self.parts)))
            self.parts.clear()

    def row(self):
        if self.cells is not None:
            self.cell()
            if any(self.cells):
                self.lines.append(' | '.join(self.cells))
            self.cells = None

    def boundary(self, tag):
        if tag in BLOCK_TAGS:
            if self.cells is None:
                self.flush()
            else:
                self.parts.append(' ')

    def handle_starttag(self, tag, attrs):
        if self.special:
            return
        a = {k: v or '' for k, v in attrs}
        if tag in ('style', 'script', 'title', 'template', 'noscript'):
            self.special = tag
            return
        if tag == 'base':
            self.base = a.get('href', '')
        if tag == 'a' and a.get('href'):
            self.anchor = (a['href'], [a.get('aria-label', ''), a.get('title', '')])
        if tag == 'tr':
            self.row()
        if tag in ('td', 'th'):
            if self.cells is None:
                self.flush()
                self.cells = []
            else:
                self.cell()
        if tag == 'sup':
            self.parts.append(' ')
        self.boundary(tag)
        if tag == 'pre':
            self.pre = True

    def handle_data(self, data):
        if self.special:
            if self.special == 'title':
                self.buffer.append(data)
            return
        self.parts.append(data)
        if self.anchor:
            self.anchor[1].append(data)

    def handle_endtag(self, tag):
        if self.special:
            if tag == self.special:
                content = ''.join(self.buffer)
                if tag == 'title' and not self.title:
                    self.title = clean(content)
                self.special = None
                self.buffer.clear()
            return
        if tag == 'a' and self.anchor:
            href, labels = self.anchor
            self.links.append((href, clean(' '.join(labels))))
            self.anchor = None
        if tag in ('tr', 'table'):
            self.row()
        self.boundary(tag)
        if tag == 'pre':
            self.pre = False

    def close(self):
        super().close()
        self.row()
        self.flush()

    def resolved_links(self, source):
        base = urljoin(source, self.base)
        found = {}
        for href, label in self.links:
            if href.startswith('#'):
                continue
            try:
                link = urljoin(base, href)
                if web_url(link):
                    found[link] = label or found.get(link) or link.split('/')[-1]
            except ValueError:
                continue
        return [{'label': label, 'url': url} for url, label in found.items()]


def limit_file_size():
    resource.setrlimit(resource.RLIMIT_FSIZE, (LIMIT, LIMIT))


def fetch(url, path, timeout):
    # Disable curlrc, URL globbing and non-web redirects. Never execute a shell.
    cmd = ['curl', '--disable', '--globoff', '--silent', '--show-error',
           '--location', '--max-redirs', '6', '--proto', '=http,https',
           '--max-time', str(timeout), '--max-filesize', str(LIMIT), '--compressed',
           '--output', str(path), '--write-out', '%{response_code}\n%{url_effective}\n%{content_type}',
           '--', url]
    # --max-filesize counts compressed bytes, so also cap what curl may write.
    result = subprocess.run(cmd, capture_output=True, text=True, preexec_fn=limit_file_size)
    if result.returncode:
        if path.exists() and path.stat().st_size >= LIMIT:
            raise ValueError('Response exceeds 32 MiB.')
        error = Unavailable if result.returncode in (52, 56, 92) else ValueError
        raise error(result.stderr.strip() or 'curl failed')
    status, final, mime = result.stdout.split('\n', 2)
    if not status.startswith('2'):
        error = Unavailable if status in ('401', '403') else ValueError
        raise error(f'HTTP {status} from {urlsplit(final).hostname}')
    return final, mime


def browser_path():
    override = os.environ.get('CHROME_BIN')
    if override:
        return shutil.which(os.path.expanduser(override))
    for name in ('google-chrome', 'chromium', 'chromium-browser', 'google-chrome-stable',
                 '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                 '/Applications/Chromium.app/Contents/MacOS/Chromium'):
        path = shutil.which(name)
        if path:
            return path
    return None


def doctor():
    """Check local executables without starting a browser or making requests."""
    curl = shutil.which('curl')
    print(f'{PROGRAM} {__version__} on {sys.platform}')
    print(f'Python {sys.version.split()[0]}  {sys.executable}')
    print('curl  ' + (curl or 'MISSING - install curl and put it on PATH'))
    print('Headless browser  ' + (browser_path() or 'optional - install Chrome or check CHROME_BIN'))
    print('PDF reader  ' + (shutil.which('pdftotext') or 'optional - install Poppler for PDFs'))
    if sys.version_info < (3, 9):
        print('Python 3.9 or newer is required.')
        return 1
    return 0 if curl else 1


def render(url, path, timeout):
    chrome = browser_path()
    if not chrome:
        raise ValueError('Set CHROME_BIN to the Chrome or Chromium executable.')
    # Headless Chrome otherwise saves page-initiated downloads to ~/Downloads
    # without asking. Restriction 3 blocks every download.
    profile = path.parent / 'profile'
    (profile / 'Default').mkdir(parents=True)
    (profile / 'Default' / 'Preferences').write_text(json.dumps({
        'download_restrictions': 3, 'download': {'default_directory': str(profile)}}))
    cmd = [chrome, '--headless', '--no-first-run', '--no-default-browser-check',
           '--disable-background-networking', '--disable-extensions',
           '--user-data-dir=' + str(profile), '--dump-dom', url]
    with path.open('wb') as out:
        result = subprocess.run(cmd, stdout=out, stderr=subprocess.PIPE, timeout=timeout)
    if result.returncode:
        raise ValueError(f'Chrome exited with status {result.returncode}. Try importing saved HTML.')
    return url, 'text/html; charset=utf-8'


# Pass both values as argv, never as AppleScript source. Save only the exact
# requested page, even if the browser navigated elsewhere while loading.
SAVE_TAB = """
on run argv
    set wanted to item 1 of argv
    set dest to POSIX file (item 2 of argv)
    tell application "Google Chrome"
        set targetTab to missing value
        set normalWindow to missing value
        considering case
            repeat with w in windows
                if mode of w is "normal" then
                    if normalWindow is missing value then set normalWindow to contents of w
                    repeat with t in tabs of w
                        if (URL of t) is wanted then
                            set targetTab to contents of t
                            exit repeat
                        end if
                    end repeat
                    if targetTab is not missing value then exit repeat
                end if
            end repeat
            if targetTab is missing value then
                if normalWindow is missing value then set normalWindow to make new window
                set targetTab to make new tab at end of tabs of normalWindow with properties {URL:wanted}
                delay 1
            end if
            repeat while loading of targetTab
                delay 0.25
            end repeat
            delay 2
            if (URL of targetTab) is not wanted then return "changed"
            save targetTab in dest as "single file"
            return "saving"
        end considering
    end tell
end run
"""


def chrome_tab(url, path, timeout):
    if sys.platform != 'darwin':
        raise ValueError('--chrome requires macOS and Google Chrome.')
    archive = path.with_suffix('.mhtml')
    deadline = time.monotonic() + timeout
    result = subprocess.run(['osascript', '-e', SAVE_TAB, url, str(archive)],
                            capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise ValueError(f'Chrome could not save the tab. {result.stderr.strip()}')
    if result.stdout.strip() != 'saving':
        raise ValueError('Chrome changed the URL. Copy the final address from the tab and retry.')
    # Chrome saves asynchronously. Wait for the final file and closing MIME boundary.
    while time.monotonic() < deadline:
        if archive.is_file():
            if archive.stat().st_size > LIMIT:
                raise ValueError('Chrome archive exceeds 32 MiB.')
            with archive.open('rb') as stream:
                headers = BytesParser().parsebytes(stream.read(8192), headersonly=True)
                boundary = headers.get_boundary()
                stream.seek(max(0, archive.stat().st_size - 512))
                tail = stream.read(512).rstrip()
            if boundary and tail.endswith(b'--' + boundary.encode() + b'--'):
                return archive
        time.sleep(0.25)
    raise ValueError('Chrome did not finish saving. Check the tab or increase --timeout.')


def unpack_mhtml(data, source):
    archive = BytesParser().parsebytes(data)
    original = archive.get('Snapshot-Content-Location')
    if source and original and original != source:
        raise ValueError('Archive URL differs from the requested URL. Copy the current tab address.')
    for part in archive.walk():
        if part.get_content_type() == 'text/html':
            return (part.get_payload(decode=True), part.get('Content-Type', ''),
                    source or original or part.get('Content-Location', ''))
    raise ValueError('Chrome archive contains no HTML page.')


def decode(data, mime):
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    match = re.search(r'charset\s*=\s*["\x27]?([\w.-]+)',
                      mime + ' ' + data[:4096].decode('ascii', 'ignore'), re.I)
    try:
        return data.decode(match[1] if match else 'utf-8-sig')
    except (LookupError, UnicodeError):
        return data.decode('cp1252', 'replace')


def read_page(path, mime, source, method, args):
    if path.stat().st_size > LIMIT:
        raise ValueError('Input exceeds 32 MiB.')
    data = path.read_bytes()
    if path.suffix.lower() in ('.mhtml', '.mht'):
        data, mime, source = unpack_mhtml(data, source)
    if data.startswith(b'%PDF-'):
        if args.html:
            raise ValueError('PDF has no HTML source.')
        if not shutil.which('pdftotext'):
            raise ValueError('Install pdftotext to read PDFs.')
        result = subprocess.run(['pdftotext', '-layout', '-enc', 'UTF-8', str(path), '-'],
                                capture_output=True, timeout=args.timeout)
        if result.returncode:
            raise ValueError('Could not read PDF.')
        data, mime = result.stdout, 'text/plain; charset=utf-8'
    if b'\x00' in data[:1024] and not data.startswith((b'\xff\xfe', b'\xfe\xff')):
        raise ValueError('Binary response. Expected a webpage or text.')

    content = decode(data, mime)
    page = Page()
    kind = mime.split(';')[0].strip().lower()
    if kind in ('text/html', 'application/xhtml+xml') or (
            not kind and re.search(r'<[a-zA-Z][^<>]*>', content)):
        page.feed(content)
        page.close()
        text = '\n'.join(page.lines)
        if not source:
            saved = re.search(r'<!-- saved from url=\(\d+\)(https?://\S+?)\s*-->', content[:4096])
            source = saved[1] if saved else ''
        check_title, check_text = error_page_fields(source, page.title, text)
        login = re.match(r'^(?:sign in|log in|login)(?:$| [|–-])', check_title, re.I)
        if BLOCKED.match(check_title) or login or (
                len(check_text) < 1500 and BLOCKED.match(check_text)):
            raise Unavailable('Received an access challenge, login or error page')
        if not args.html and re.fullmatch(
                r'(?:loading[. …]*|(?:please |you need to )?enable javascript.*)', text, re.I | re.S):
            raise Unavailable('Page requires JavaScript')
    else:
        text = content
    if not (content if args.html else text).strip():
        raise Unavailable('Empty or unreadable response')
    if args.html:
        return content
    if args.json:
        return json.dumps(dict(url=source or None, method=method, title=page.title,
                               text=text, links=page.resolved_links(source)), ensure_ascii=False, indent=2)
    if args.links:
        return '\n'.join(f"{item['url']}\t{item['label']}" for item in page.resolved_links(source))
    if page.title:
        text = page.title + '\n\n' + text
    return text


def saved_path(item, args):
    ext = '.json' if args.json else '.html' if args.html else '.links.txt' if args.links else '.txt'
    host = urlsplit(item).hostname or 'page'
    prefix = re.sub('[^a-zA-Z0-9.-]', '-', host)[:64]
    digest = sha256(item.encode()).hexdigest()[:20]
    return Path('captures') / (prefix + '-' + digest + ext)


def save_result(item, args, result):
    dest = saved_path(item, args)
    dest.parent.mkdir(exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=dest.parent, delete=False) as file:
        file.write(result)
    os.replace(file.name, dest)
    print(f'Saved {dest.resolve()}', file=sys.stderr)


def read_input(item, args):
    if args.mode == 'offline':
        saved = saved_path(item, args)
        if not saved.is_file():
            raise ValueError('No saved copy for this exact URL and format.')
        return saved.read_text(encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='curlpp-') as tmp:
        path = Path(tmp) / 'input'
        if item == '-':
            path.write_bytes(sys.stdin.buffer.read(LIMIT + 1))
            return read_page(path, '', '', 'stdin', args)
        if not web_url(item):
            if '://' in item:
                raise ValueError('Use an HTTP(S) URL without credentials.')
            path = Path(item).expanduser().resolve()
            if not path.is_file():
                raise ValueError('Supply a full HTTP(S) URL or a saved file.')
            mime = 'text/plain' if path.suffix.lower() == '.txt' else ''
            return read_page(path, mime, '', 'file', args)

        if args.mode in ('auto', 'curl'):
            try:
                source, mime = fetch(item, path, args.timeout)
                return read_page(path, mime, source, 'curl', args)
            except Unavailable as exc:
                if args.mode == 'curl':
                    raise
                print(f'{PROGRAM}: {terminal_safe(str(exc))}. Trying headless Chrome.', file=sys.stderr)
        if args.mode != 'chrome':
            source, mime = render(item, path, args.timeout)
            return read_page(path, mime, source, 'headless', args)
        parsed = urlsplit(item)
        if not parsed.path:
            item = parsed._replace(path='/').geturl()
        archive = chrome_tab(item, path, args.timeout)
        return read_page(archive, '', item, 'chrome', args)


def completion(shell, parser):
    """Use the parser's flags so new switches appear in both shells."""
    flags = ' '.join(flag for action in parser._actions for flag in action.option_strings)
    function = '_curl_plus_plus' if PROGRAM == 'curl++' else '_deadhead'
    if shell == 'bash':
        return """%s() {
    local current="${COMP_WORDS[COMP_CWORD]}" options
    COMPREPLY=()
    case "${COMP_WORDS[COMP_CWORD-1]}" in
        --completion) options='bash zsh' ;;
        --output|-o|--timeout|--search|--) return 0 ;;
        *) [[ $current == -* ]] || return 0
           options='%s' ;;
    esac
    COMPREPLY=( $(compgen -W "$options" -- "$current") )
}
complete -o default -F %s %s""" % (function, flags, function, PROGRAM)
    specs = []
    for flag in flags.split():
        spec = {'--completion': ':shell:(bash zsh)', '--timeout': ':seconds:', '--search': ':query:',
                '--output': ':output file:_files', '-o': ':output file:_files'}.get(flag, '')
        specs.append("'" + flag + spec + "'")
    return """#compdef %(name)s
%(function)s() {
    _arguments %(specs)s '*:input:_files'
}
if [[ ${service:-} == '%(name)s' ]]; then
    %(function)s "$@"
else
    compdef %(function)s %(name)s
fi""" % dict(name=PROGRAM, function=function, specs=' '.join(specs))


def main(argv=None):
    parser = argparse.ArgumentParser(prog=PROGRAM, description=__doc__)
    parser.add_argument('--version', action='version', version=f'{PROGRAM} {__version__}')
    parser.add_argument('--doctor', action='store_true', help='check required and optional tools offline')
    parser.add_argument('--completion', choices=('bash', 'zsh'), help='print shell completion code')
    target = parser.add_mutually_exclusive_group()
    target.add_argument('input', metavar='URL', nargs='?', help='URL, local file, or - for stdin')
    target.add_argument('--search', metavar='QUERY', help='send a quoted query to Brave Search')
    mode = parser.add_mutually_exclusive_group()
    for flag, help_text in [
            ('auto', 'try curl then headless Chrome on access errors (default)'),
            ('chrome', 'use regular visible Chrome on macOS (explicit opt-in)'),
            ('offline', 'read the last --save result for this URL and format without network access'),
            ('curl', 'use curl only')]:
        mode.add_argument('--' + flag, action='store_const', const=flag, dest='mode', help=help_text)
    mode.add_argument('--headless', '--render', action='store_const', const='render',
                      dest='mode', help='skip curl and use headless Chrome directly')
    parser.set_defaults(mode='auto')
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument('--html', action='store_true', help='print decoded HTML instead of readable text')
    fmt.add_argument('--links', action='store_true', help='print HTTP(S) links and labels')
    fmt.add_argument('--json', action='store_true', help='print URL, method, title, text and links as JSON')
    files = parser.add_mutually_exclusive_group()
    files.add_argument('-o', '--output', type=Path, help='write to a file instead of stdout')
    files.add_argument('--save', action='store_true', help='also update the local copy in ./captures/')
    parser.add_argument('--timeout', type=int, default=45, help='seconds per command (default: 45)')
    args = parser.parse_args(argv)
    if args.doctor:
        return doctor()
    if args.completion:
        print(completion(args.completion, parser))
        return 0
    if args.timeout < 1:
        parser.error('timeout must be positive')
    if args.search is not None:
        if not args.search.strip():
            parser.error('--search requires a nonempty query')
        args.input = 'https://search.brave.com/search?' + urlencode({'q': args.search})
    if not args.input and sys.stdin.isatty():
        print('Paste URL: ', file=sys.stderr, end='', flush=True)
        args.input = sys.stdin.readline().strip()
    if not args.input:
        parser.error('a URL or file is required')
    try:
        result = read_input(args.input, args)
        if not args.html:
            result = terminal_safe(result)
        if result and not result.endswith('\n'):
            result += '\n'
        if args.save and args.mode != 'offline':
            save_result(args.input, args, result)
        if args.output:
            with open(args.output, 'w', encoding='utf-8', opener=private_file) as file:
                file.write(result)
        else:
            sys.stdout.write(terminal_safe(result) if sys.stdout.isatty() else result)
            sys.stdout.flush()
    except BrokenPipeError:
        return 0
    except subprocess.TimeoutExpired:
        print(f'{PROGRAM}: timeout. Increase --timeout to wait longer.', file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f'{PROGRAM}: ' + terminal_safe(str(exc)), file=sys.stderr)
        return 1
    return 0


def private_file(path, flags):
    return os.open(path, flags, 0o600)


if __name__ == '__main__':
    sys.exit(main())
