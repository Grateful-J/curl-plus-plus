"""Offline tests for the CLI and per-user installation."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import curlpp


ROOT = Path(__file__).resolve().parent


class InstallationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'test home'
        self.home.mkdir()
        self.prefix = self.home / '.local'
        self.binary = self.prefix / 'bin/deadhead'
        self.env = dict(os.environ, HOME=str(self.home))
        self.env.pop('PREFIX', None)

    def command(self, *args, ok=True, **kwargs):
        result = subprocess.run(args, cwd=self.home, env=self.env, text=True,
                                capture_output=True, **kwargs)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout

    def install(self, *args, **kwargs):
        return self.command('bash', ROOT / 'install.sh', *args, **kwargs)

    def uninstall(self, *args, **kwargs):
        return self.command('bash', ROOT / 'uninstall.sh', *args, **kwargs)

    def test_install_upgrade_and_remove(self):
        self.install()
        self.install()
        self.env['PATH'] = str(self.binary.parent) + os.pathsep + self.env['PATH']
        self.assertEqual(self.command('deadhead', '--version').strip(), 'deadhead ' + curlpp.__version__)
        self.assertEqual(self.command('curl++', '--version').strip(), 'curl++ ' + curlpp.__version__)
        self.assertIn('Python', self.command('curl++', '--doctor'))
        self.assertEqual(self.command('curl++', '--save', '-', input='<p>OK</p>'), 'OK\n')
        self.uninstall()
        self.uninstall()
        self.assertFalse(self.binary.exists())
        self.assertFalse((self.prefix / 'bin/curl++').exists())
        self.assertTrue(list((self.home / 'captures').glob('*.txt')))

    def test_upgrade_legacy_manifest(self):
        old = self.prefix / 'bin/curl++'
        old.parent.mkdir(parents=True)
        old.write_text('old version')
        manifest = self.prefix / 'share/curl-plus-plus/install.cksum'
        manifest.parent.mkdir(parents=True)
        checksum = self.command('cksum', input=old.read_text()).strip()
        manifest.write_text(checksum + ' bin/curl++\n')
        self.install()
        self.assertEqual(old.read_bytes(), self.binary.read_bytes())
        self.assertEqual(self.command(old, '--version').strip(), 'curl++ ' + curlpp.__version__)
        self.uninstall()
        self.assertFalse(old.exists())
        self.assertFalse(self.binary.exists())

    def test_legacy_collision_leaves_deadhead_uninstalled(self):
        old = self.prefix / 'bin/curl++'
        old.parent.mkdir(parents=True)
        old.write_text('other program')
        self.install(ok=False)
        self.assertFalse(self.binary.exists())
        self.assertEqual(old.read_text(), 'other program')

    def test_protect_existing_files_and_modified_install(self):
        self.binary.parent.mkdir(parents=True)
        self.binary.write_text('another program')
        self.install(ok=False)
        self.uninstall(ok=False)
        self.assertEqual(self.binary.read_text(), 'another program')
        self.binary.unlink()
        self.install()
        self.binary.write_text('locally modified')
        self.uninstall(ok=False)
        self.assertEqual(self.binary.read_text(), 'locally modified')

    def test_custom_prefix_and_bash_completion(self):
        prefix = self.home / 'tools'
        self.install('--prefix', prefix)
        self.assertFalse(self.binary.exists())
        script = prefix / 'share/bash-completion/completions/deadhead'
        matches = self.command('bash', '-c', """
            source "$1"
            COMP_WORDS=(deadhead --hea)
            COMP_CWORD=1
            _deadhead
            echo "${COMPREPLY[@]}"
        """, 'bash', script)
        self.assertEqual(matches.strip(), '--headless')
        self.uninstall('--prefix', prefix)
        self.assertFalse(script.exists())

    @unittest.skipUnless(shutil.which('zsh'), 'zsh unavailable')
    def test_zsh_completion(self):
        self.install()
        self.command('zsh', '-f', '-c', """
            fpath=("$HOME/.local/share/zsh/site-functions" $fpath)
            autoload -Uz compinit
            compinit -i -D
            [[ ${_comps[curl++]} = _curl++ ]] || exit 1
            [[ ${_comps[deadhead]} = _deadhead ]] || exit 1
            _arguments() { [[ "$*" == *--headless* ]] }
            service=curl++
            _curl++
            service=deadhead
            _deadhead
        """)

    def test_piped_script_ignores_current_directory(self):
        for name in ('curlpp.py', 'install.sh'):
            (self.home / name).write_text('touch ran\nopen("ran", "w")')
        for script in ('install.sh', 'uninstall.sh'):
            self.command('bash', input=(ROOT / script).read_text(), ok=False)
        self.assertFalse((self.home / 'ran').exists())
        self.assertFalse(self.prefix.exists())

    def test_cdpath_and_plain_sh(self):
        self.env['CDPATH'] = str(ROOT.parent)
        for script in ('install.sh', 'uninstall.sh'):
            subprocess.run(['sh', f'{ROOT.name}/{script}'], cwd=ROOT.parent, env=self.env,
                           check=True, capture_output=True)
            self.assertEqual(self.binary.exists(), script == 'install.sh')

    def test_permissions_ignore_loose_umask(self):
        self.command('sh', '-c', 'umask 000; exec bash "$1"', 'sh', ROOT / 'install.sh')
        for path in (self.prefix, *self.prefix.rglob('*')):
            self.assertFalse(path.stat().st_mode & 0o022, path)

    @unittest.skipIf(os.geteuid() == 0, 'root ignores directory permissions')
    def test_retry_after_interrupted_install(self):
        locked = self.prefix / 'share/zsh/site-functions'
        locked.mkdir(parents=True)
        for finish in (self.install, self.uninstall):
            locked.chmod(0o500)
            self.install(ok=False)
            locked.chmod(0o700)
            finish()
            self.assertEqual(self.binary.exists(), finish == self.install)
            self.uninstall()

    def test_refuse_sudo_in_home(self):
        stub = self.home / 'stub'
        stub.mkdir()
        (stub / 'id').write_text('#!/bin/sh\necho 0\n')
        (stub / 'id').chmod(0o755)
        self.env.update(PATH=f"{stub}{os.pathsep}{self.env['PATH']}", SUDO_USER='someone')
        self.install(ok=False)
        self.assertFalse(self.prefix.exists())
        self.install('--prefix', self.home / 'shared')

    def test_printed_path_step_works(self):
        for shell, args in (('bash', ('-c',)), ('zsh', ('-f', '-c'))):
            if not shutil.which(shell):
                continue
            self.env['SHELL'] = '/bin/' + shell
            step, = [line for line in self.install().splitlines() if line.startswith('    echo')]
            self.command(shell, *args, step)
            profile = self.home / step.split('~/')[-1]
            found = self.command(shell, *args, 'PATH=/usr/bin:/bin; . "$1"; command -v deadhead', shell, profile)
            self.assertEqual(found.strip(), str(self.binary))

    def test_explain_missing_requirements(self):
        stub = self.home / 'stub'
        stub.mkdir()
        (stub / 'python3').write_text('#!/bin/sh\nexit 1\n')
        (stub / 'python3').chmod(0o755)
        self.env['PATH'] = f"{stub}{os.pathsep}{self.env['PATH']}"
        result = subprocess.run(['bash', ROOT / 'install.sh'], env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('Nothing was installed', result.stderr)
        self.assertIn('not installed', self.uninstall())

    def test_missing_curl(self):
        with patch('curlpp.shutil.which', return_value=None), patch('builtins.print'):
            self.assertEqual(curlpp.main(['--doctor']), 1)

    def test_missing_optional_browser(self):
        with patch.dict(os.environ, CHROME_BIN=str(self.home / 'missing')):
            self.assertIsNone(curlpp.browser_path())
            with patch('builtins.print'):
                self.assertEqual(curlpp.main(['--doctor']), 0)
