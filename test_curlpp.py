import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import curlpp


HTML = """<!doctype html>
<title>Station news</title><base href="/articles/">
<style>body {color: black}</style><script>const secret = 2</script>
<h1>Community</h1><p>Local <strong>news</strong> &amp; events</p>
<table><tr><th>Day</th><th>Event</th></tr>
<tr><td><div>Friday</div></td><td>Book&nbsp;club</td></tr></table>
<a href="1">Details</a><a href="1">More details</a>
<a href="javascript:void(0)">Skip</a><a href="#top">Top</a>"""
URL = 'https://example.org/p?topic=[1]&test=2'


def html_response(body, final=None):
    def read(url, path, timeout):
        path.write_text(body, encoding='utf-8')
        return final or url, 'text/html'
    return read


class ReaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / 'test.html'
        self.file.write_text(HTML)
        self.archive = self.root / 'tab.mhtml'
        self.archive.write_bytes(f"""Snapshot-Content-Location: {URL}
MIME-Version: 1.0
Content-Type: multipart/related; boundary=abc

--abc
Content-Type: text/html; charset=UTF-8
Content-Transfer-Encoding: quoted-printable

<title>Tab</title><p>Open=C2=A0page</p><a href=3D"/next">Next</a>
--abc
Content-Type: text/html

<p>Unrelated frame</p>
--abc--
""".encode())

    def cli(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            result = curlpp.main(list(map(str, args)))
        self.assertEqual(result, code, err.getvalue())
        self.error = err.getvalue()
        return out.getvalue()

    def test_command_names_and_snapshot_compatibility(self):
        root = Path(__file__).resolve().parent
        for name in ('deadhead', 'curl++'):
            command = root / name
            def run(*args, stdin=None):
                return subprocess.run([command, *args], text=True, input=stdin, cwd=self.root,
                                      check=True, capture_output=True).stdout
            with self.subTest(name=name):
                self.assertEqual(run('--version'), f'{name} {curlpp.__version__}\n')
                self.assertIn('usage: ' + name, run('--help'))
                self.assertTrue(run('--doctor').startswith(name + ' '))
                self.assertIn('#compdef ' + name, run('--completion', 'zsh'))
                self.assertTrue(run('--completion', 'bash').strip().endswith(' ' + name))
        subprocess.run([root / 'curl++', '--save', '-'], input='<p>Saved</p>', text=True,
                       cwd=self.root, check=True, capture_output=True)
        self.assertEqual(subprocess.check_output([root / 'deadhead', '--offline', '-'],
                                                 cwd=self.root, text=True), 'Saved\n')

    def test_terminal_text(self):
        text = self.cli(self.file)
        self.assertTrue(text.startswith('Station news\n'))
        self.assertIn('Local news & events', text)
        self.assertIn('Friday | Book club', text)
        self.assertNotIn('secret', text)
        self.assertNotIn('black', text)

    def test_html_and_links(self):
        self.file.write_text('<!-- saved from url=(0021)https://example.org/p -->' + HTML)
        self.assertEqual(self.cli('--links', self.file), 'https://example.org/articles/1\tMore details\n')
        self.assertIn(HTML, self.cli('--html', self.file))

    def test_duplicate_image_link_preserves_label(self):
        self.file.write_text('<a href="https://example.org/">Product catalog</a>'
                             '<a href="https://example.org/"><img src="cover.jpg"></a>')
        self.assertEqual(self.cli('--links', self.file), 'https://example.org/\tProduct catalog\n')
        self.assertEqual(json.loads(self.cli('--json', self.file))['links'],
                         [{'url': 'https://example.org/', 'label': 'Product catalog'}])

    def test_http_charset_and_redirect(self):
        def curl(cmd, **kwargs):
            self.assertEqual(cmd[-1], URL)
            self.assertIn('--globoff', cmd)
            Path(cmd[cmd.index('--output') + 1]).write_bytes(b'<p>caf\xe9</p>')
            return subprocess.CompletedProcess(cmd, 0, '200\nhttps://example.org/new\ntext/html; charset=windows-1252')
        with patch('curlpp.subprocess.run', side_effect=curl):
            record = json.loads(self.cli('--json', URL))
        self.assertEqual(record['text'], 'café')
        self.assertEqual(record['url'], 'https://example.org/new')
        self.assertEqual(record['method'], 'curl')

    def test_decompressed_size_limit(self):
        writer = [sys.executable, '-c', 'import sys\nwith open(sys.argv[1], "wb") as f: f.write(bytes(4096))']
        run = subprocess.run
        def curl(cmd, **kwargs):
            return run(writer + [cmd[cmd.index('--output') + 1]], **kwargs)
        with patch('curlpp.LIMIT', 1024), patch('curlpp.subprocess.run', side_effect=curl):
            self.assertFalse(self.cli('--curl', URL, code=1))
        self.assertIn('exceeds 32 MiB', self.error)

    def test_auto_fallback(self):
        response = subprocess.CompletedProcess([], 0, f'403\n{URL}\ntext/html')
        def render(url, path, timeout):
            path.write_text(HTML)
            return url, 'text/html'
        with patch('curlpp.subprocess.run', return_value=response), patch('curlpp.render', side_effect=render), \
                patch('curlpp.chrome_tab') as tab:
            record = json.loads(self.cli('--json', URL))
            tab.assert_not_called()
        self.assertEqual(record['method'], 'headless')
        self.assertIn('Book club', record['text'])
        self.assertIn('403', self.error)

    def test_search_placeholders_render_once(self):
        for url, body in (
                ('https://www.google.com/search?q=hinges',
                 "<title>Google Search</title>If you’re having trouble accessing Google Search, "
                 "please <a href='/search'>click here</a>, or send feedback."),
                ('https://duckduckgo.com/?q=hinges',
                 '<title>hinges at DuckDuckGo</title><a href="/">DuckDuckGo</a>')):
            render = html_response('<a href="https://example.org/">Hinges</a>')
            with self.subTest(url=url), patch('curlpp.fetch', side_effect=html_response(body)), \
                    patch('curlpp.render', side_effect=render) as chrome:
                self.assertFalse(self.cli('--curl', '--links', url, code=1))
                chrome.assert_not_called()
                result = json.loads(self.cli('--json', url))
                chrome.assert_called_once()
                self.assertEqual(result['method'], 'headless')
                self.assertEqual(result['text'], 'Hinges')

    def test_search_challenges_are_terminal_errors(self):
        google = '<div>About this page</div>Our systems have detected unusual traffic from your computer network.'
        duck = ('<p>Unfortunately, bots use DuckDuckGo too.</p>'
                '<p>Please complete the following challenge to confirm this search was made by a human.</p>')
        for url, body in (
                ('https://www.google.com/search?q=hinges', google),
                ('https://duckduckgo.com/?q=hinges', '<nav>Menu</nav>' + duck),
                ('https://html.duckduckgo.com/html/?q=hinges', duck),
                ('https://search.brave.com/search?q=hinges', '<title>PoW Captcha - Brave Search</title>Wait')):
            challenge = html_response(body)
            with self.subTest(url=url), patch('curlpp.fetch', side_effect=challenge), \
                    patch('curlpp.render', side_effect=challenge) as chrome:
                self.assertFalse(self.cli('--json', url, code=1))
                chrome.assert_not_called()
                self.assertIn('challenge', self.error)
                self.assertFalse(self.cli('--headless', '--html', url, code=1))
                self.assertIn('challenge', self.error)

    def test_search_detection_preserves_real_pages(self):
        for url, text in (
                (URL, 'Unfortunately, bots use DuckDuckGo too.'),
                ('https://duckduckgo.com/?q=xyz', 'DuckDuckGo\nNo results found for xyz'),
                ('https://www.google.com/search?q=traffic',
                 'Results\nOur systems have detected unusual traffic from your computer network.')):
            fetch = html_response('<p>' + text.replace('\n', '<br>') + '</p>')
            with self.subTest(url=url), patch('curlpp.fetch', side_effect=fetch):
                self.assertEqual(self.cli('--curl', url), text + '\n')

    def test_search_query_is_not_an_error_message(self):
        for url, title, query in (
                ('https://www.google.co.uk/search?q=404+page+design', '404 page design - Google Search', '404 page design'),
                ('https://duckduckgo.com/?q=access+denied', 'access denied at DuckDuckGo', 'access denied'),
                ('https://search.brave.com/search?q=login', 'login - Brave Search', 'login'),
                ('https://search.brave.com/search?q=captcha', 'captcha - Brave Search', 'captcha')):
            body = f'<title>{title}</title><div>{query}</div><div>{query}</div><a href="https://example.org/">Result</a>'
            with self.subTest(url=url), patch('curlpp.fetch', side_effect=html_response(body)), \
                    patch('curlpp.render') as chrome:
                self.assertEqual(self.cli('--links', url), 'https://example.org/\tResult\n')
                chrome.assert_not_called()

    def test_real_error_with_search_query(self):
        for body in ('<title>403 Forbidden</title>Denied',
                     '<title>hinges - Brave Search</title><div>hinges</div>Access denied'):
            with self.subTest(body=body), patch('curlpp.fetch', side_effect=html_response(body)):
                self.assertFalse(self.cli('--curl', '--search', 'hinges', code=1))

    def test_search_redirects_stop_before_rendering(self):
        for final in ('https://www.google.co.uk/sorry/index?continue=private',
                      'https://consent.google.com/m?continue=private',
                      'https://search.brave.com/captcha/?return=private'):
            with self.subTest(final=final), patch('curlpp.fetch', side_effect=html_response('<p>Wait</p>', final)), \
                    patch('curlpp.render') as chrome:
                self.assertFalse(self.cli('--links', URL, code=1))
                self.assertNotIn('private', self.error)
                chrome.assert_not_called()

    def test_challenge_after_placeholder_preserves_snapshot(self):
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        url = 'https://duckduckgo.com/?ia=web&q=hinges'
        with patch('curlpp.fetch', side_effect=html_response(HTML)):
            saved = self.cli('--save', url)
        body = ('<p>Unfortunately, bots use DuckDuckGo too.</p>'
                '<p>Please complete the following challenge to confirm this search was made by a human.</p>')
        with patch('curlpp.fetch', side_effect=html_response('<a href="/">DuckDuckGo</a>')) as fetch, \
                patch('curlpp.render', side_effect=html_response(body)) as chrome, patch('curlpp.chrome_tab') as tab:
            self.assertFalse(self.cli('--save', url, code=1))
            self.assertIn('--search', self.error)
            self.assertEqual(self.cli('--offline', url), saved)
            fetch.assert_called_once()
            chrome.assert_called_once()
            self.assertEqual(chrome.call_args.args[0], url)
            tab.assert_not_called()

    def test_search_rate_limit_does_not_retry(self):
        response = subprocess.CompletedProcess([], 0, '429\nhttps://search.brave.com/search?q=test\ntext/html')
        with patch('curlpp.subprocess.run', return_value=response) as run, patch('curlpp.render') as chrome:
            self.assertFalse(self.cli('--search', 'test', code=1))
            self.assertIn('HTTP 429', self.error)
            run.assert_called_once()
            chrome.assert_not_called()

    def test_search_query_and_offline_copy(self):
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        query = 'site:example.org café + tea & milk#1'
        expected = 'https://search.brave.com/search?q=site%3Aexample.org+caf%C3%A9+%2B+tea+%26+milk%231'
        def fetch(item, path, timeout):
            self.assertEqual(item, expected)
            path.write_text('<a href="https://example.org/">Result</a>')
            return item, 'text/html'
        with patch('curlpp.fetch', side_effect=fetch) as request:
            saved = self.cli('--save', '--json', '--search', query)
            self.assertEqual(json.loads(saved)['url'], expected)
            self.assertEqual(saved, self.cli('--offline', '--json', '--search', query))
            self.assertFalse(self.cli('--offline', '--json', '--search', query + 'x', code=1))
            self.assertFalse(self.cli('--offline', '--links', '--search', query, code=1))
            request.assert_called_once()

    def test_search_requires_only_a_query(self):
        for args in (('--search', '  '), ('--search', 'query', URL)):
            with self.assertRaises(SystemExit) as error, contextlib.redirect_stderr(io.StringIO()):
                curlpp.main(list(args))
            self.assertEqual(error.exception.code, 2)

    def test_chrome_opt_in(self):
        with patch('curlpp.chrome_tab', return_value=self.archive):
            record = json.loads(self.cli('--chrome', '--json', URL))
        self.assertEqual(record['method'], 'chrome')
        self.assertIn('Open page', record['text'])
        self.assertNotIn('Unrelated frame', record['text'])
        self.assertEqual(record['links'][0]['url'], 'https://example.org/next')

    def test_http_errors(self):
        for status, mode in ((403, '--curl'), (429, '--auto'), (503, '--auto')):
            response = subprocess.CompletedProcess([], 0, f'{status}\n{URL}\ntext/html')
            with patch('curlpp.subprocess.run', return_value=response), patch('curlpp.chrome_tab') as tab:
                self.assertFalse(self.cli(mode, URL, code=1))
                tab.assert_not_called()
                self.assertIn(f'HTTP {status}', self.error)

    def test_challenge_and_empty_pages(self):
        for body in ('<title>Access Denied</title><h1>403</h1>',
                     '<div>Powered and protected by</div>Privacy',
                     '<title>Just a moment...</title>Wait',
                     '<script>load()</script>', '<p>Loading…</p>'):
            self.file.write_text(body)
            self.assertFalse(self.cli(self.file, code=1))

    def test_file_output_and_failed_read(self):
        dest = self.root / 'page.txt'
        self.assertFalse(self.cli('-o', dest, self.file))
        self.assertIn('Book club', dest.read_text())
        self.assertFalse(self.cli('-o', dest, 'file:///etc/hosts', code=1))
        self.assertIn('Book club', dest.read_text())

    def test_save_also_prints(self):
        cwd = Path.cwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.root)
        data = self.cli('--save', self.file)
        saved, = Path('captures').glob('*.txt')
        self.assertEqual(data, saved.read_text())

    def test_offline(self):
        cwd = Path.cwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.root)
        with patch('curlpp.chrome_tab', return_value=self.archive):
            saved = self.cli('--chrome', '--save', URL)
        with patch('curlpp.subprocess.run', side_effect=AssertionError):
            self.assertEqual(saved, self.cli('--offline', URL))
            self.assertFalse(self.cli('--offline', '--json', URL, code=1))
            self.assertFalse(self.cli('--offline', URL + 'x', code=1))

    def test_read_stdin(self):
        with patch('curlpp.sys.stdin', io.TextIOWrapper(io.BytesIO(b'<p>Hello</p>'))):
            self.assertEqual('Hello\n', self.cli('-'))

    def test_chrome_aborts_on_redirect(self):
        response = subprocess.CompletedProcess([], 0, 'changed\n')
        with patch('curlpp.sys.platform', 'darwin'), patch(
                'curlpp.subprocess.run', return_value=response) as run:
            self.assertFalse(self.cli('--chrome', URL, code=1))
        self.assertIn('changed the URL', self.error)
        self.assertEqual(run.call_args.args[0][-2], URL)
        self.assertNotIn(URL, curlpp.SAVE_TAB)

    def test_headless_blocks_downloads(self):
        def chrome(cmd, **kwargs):
            profile, = [Path(arg.split('=', 1)[1]) for arg in cmd if arg.startswith('--user-data-dir=')]
            prefs = json.loads((profile / 'Default/Preferences').read_text())
            self.assertEqual(prefs['download_restrictions'], 3)
            self.assertEqual(prefs['download']['default_directory'], str(profile))
            kwargs['stdout'].write(b'<p>Rendered</p>')
            return subprocess.CompletedProcess(cmd, 0)
        with patch('curlpp.browser_path', return_value='chrome'), \
                patch('curlpp.subprocess.run', side_effect=chrome):
            self.assertEqual(self.cli('--headless', URL), 'Rendered\n')

    def test_wrong_archive(self):
        with patch('curlpp.chrome_tab', return_value=self.archive):
            self.assertFalse(self.cli('--chrome', 'https://example.org/different', code=1))
        self.assertIn('differs', self.error)

    def test_many_unclosed_tags(self):
        # A backtracking search takes minutes on this input.
        self.file.write_text('<a' * 500_000)
        start = time.monotonic()
        self.cli(self.file)
        self.assertLess(time.monotonic() - start, 10)

    def test_control_codes(self):
        self.assertEqual(curlpp.terminal_safe('a\x1bb\x9bc\n'), 'abc\n')
        self.file.write_text('<p>a\x1b[2Jb\x9bc</p>', encoding='utf-8')
        self.assertEqual(self.cli(self.file), 'a[2Jbc\n')
        dest = self.root / 'page.txt'
        self.cli('-o', dest, self.file)
        self.assertEqual(dest.read_text(), 'a[2Jbc\n')
        self.assertNotIn('\x9b', self.cli('--json', self.file))
        self.assertIn('\x1b', self.cli('--html', self.file))


if __name__ == '__main__':
    unittest.main()
