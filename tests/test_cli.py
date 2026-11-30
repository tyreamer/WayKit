"""`lectic setup` connects whatever assistants are present, verifies the server, and is safe to repeat."""
import io
import json
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from support import isolate_home
import cli


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.user = self.base / 'user'; self.user.mkdir()
        self.home = isolate_home(self, self.base)
        patch('cli.Path.home', return_value=self.user).start(); self.addCleanup(patch.stopall)
        patch('cli.shutil.which', side_effect=lambda name: None).start()
        patch('cli.sys.stdin', io.StringIO()).start()  # never interactive in tests

    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out): code = cli.main(list(args))
        return code, out.getvalue()

    def test_setup_connects_present_assistants_by_editing_their_configs(self):
        (self.user / '.claude.json').write_text(json.dumps({'projects': {}, 'mcpServers': {'other': {'command': 'x'}}}), encoding='utf-8')
        (self.user / '.codex').mkdir(); (self.user / '.codex/config.toml').write_text('model = "gpt-5"\n', encoding='utf-8')
        code, out = self.run_cli('setup', '--yes')
        self.assertEqual(code, 0, out)
        self.assertIn('Claude Code  connected', out); self.assertIn('Codex        connected', out)
        self.assertIn(str(self.home.resolve()), out); self.assertIn('Save this for later', out)
        claude = json.loads((self.user / '.claude.json').read_text(encoding='utf-8'))
        self.assertEqual(claude['mcpServers']['other'], {'command': 'x'})  # nothing else touched
        server = claude['mcpServers']['lectic']
        self.assertEqual([server['command']] + server['args'], cli.server_command())
        codex = (self.user / '.codex/config.toml').read_text(encoding='utf-8')
        self.assertTrue(codex.startswith('model = "gpt-5"\n'))
        self.assertIn('[mcp_servers.lectic]', codex); self.assertIn('"serve"', codex)
        # The recorded command really starts the server.
        probe = subprocess.run(cli.server_command(), input='{"jsonrpc":"2.0","id":1,"method":"ping"}\n',
                               capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(json.loads(probe.stdout.strip())['result'], {})
        # Running setup again changes nothing.
        before = (self.user / '.claude.json').read_text(encoding='utf-8'), codex
        self.assertEqual(self.run_cli('setup', '--yes')[0], 0)
        self.assertEqual(before, ((self.user / '.claude.json').read_text(encoding='utf-8'), (self.user / '.codex/config.toml').read_text(encoding='utf-8')))

    def test_setup_prefers_the_claude_cli_and_replaces_a_stale_entry(self):
        calls = []
        def fake_run(command, **kwargs):
            calls.append(command)
            if command[1:3] == ['mcp', 'add'] and len(calls) == 1:
                return subprocess.CompletedProcess(command, 1, '', 'MCP server lectic already exists in user config')
            return subprocess.CompletedProcess(command, 0, '', '')
        with patch('cli.shutil.which', side_effect=lambda name: 'claude' if name == 'claude' else None), \
             patch('cli.subprocess.run', side_effect=fake_run):
            self.assertEqual(cli.connect_claude(), 'connected')
        self.assertEqual([c[1:3] for c in calls], [['mcp', 'add'], ['mcp', 'remove'], ['mcp', 'add']])
        self.assertEqual(calls[-1][calls[-1].index('--') + 1:], cli.server_command())

    def test_setup_explains_when_no_assistant_is_present(self):
        code, out = self.run_cli('setup', '--yes')
        self.assertEqual(code, 1)
        self.assertIn('Claude Code  not installed', out); self.assertIn('Codex        not installed', out)
        self.assertIn('No supported assistant was found', out); self.assertIn(' '.join(cli.server_command()), out)

    def fake_cloudflared(self, lines, exit_after=0.5):
        """A stand-in for the real tunnel binary: prints what cloudflared prints, then exits."""
        script = self.base / 'fake_cloudflared.py'
        body = 'import sys, time\n' + ''.join(f'print({line!r}, flush=True)\n' for line in lines) + f'time.sleep({exit_after})\n'
        script.write_text(body, encoding='utf-8')
        if sys.platform == 'win32':
            launcher = self.base / 'cloudflared.cmd'
            launcher.write_text(f'@echo off\r\n"{sys.executable}" "{script}" %*\r\n', encoding='utf-8')
        else:
            launcher = self.base / 'cloudflared'
            launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding='utf-8'); launcher.chmod(0o755)
        return str(launcher)

    def test_share_opens_a_tunnel_and_prints_one_link_with_hosted_instructions(self):
        launcher = self.fake_cloudflared(['2025-01-01 INF Requesting new quick Tunnel', '2025-01-01 INF |  https://brave-fox-1234.trycloudflare.com  |'])
        which = lambda name: launcher if name == 'cloudflared' else None
        with patch('cli.shutil.which', side_effect=which):
            code, out = self.run_cli('share', '--port', '0')
        self.assertEqual(code, 0, out)
        token = json.loads((self.home / 'server.json').read_text(encoding='utf-8'))['token']
        for expected in ('ChatGPT', 'Claude', 'Gemini CLI', 'The tunnel closed'):
            self.assertIn(expected, out)
        self.assertTrue('waykit connect' in out or 'lectic connect' in out)
        self.assertFalse((self.home / 'share-link.json').exists())  # the link is retired when sharing stops
        # The same secret is reused next time, unless a new link is requested.
        with patch('cli.shutil.which', side_effect=which):
            self.assertIn(token, self.run_cli('share', '--port', '0')[1])
            self.assertNotIn(token, self.run_cli('share', '--port', '0', '--new-link')[1])

    def test_status_shows_a_live_share_link_and_forgets_a_dead_one(self):
        """An assistant should not have to scrape `share` output to find the link."""
        import threading
        from lectic_mcp import serve_http
        httpd = serve_http(self.base, port=0, announce=None)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close); self.addCleanup(httpd.shutdown)
        local = f'http://127.0.0.1:{httpd.server_address[1]}'
        self.home.mkdir(parents=True, exist_ok=True)
        record = self.home / 'share-link.json'
        record.write_text(json.dumps({'link': local + '/t/secret/mcp', 'local': local, 'started_at': 'now'}), encoding='utf-8')
        self.assertEqual(cli.live_link(self.home), local + '/t/secret/mcp')
        self.assertIn(local + '/t/secret/mcp', self.run_cli('status')[1])
        self.assertIn('(live)', self.run_cli('status')[1])
        # A record left behind by a server that is gone is checked, not believed.
        record.write_text(json.dumps({'link': 'http://127.0.0.1:9/t/secret/mcp', 'local': 'http://127.0.0.1:9', 'started_at': 'now'}), encoding='utf-8')
        self.assertIsNone(cli.live_link(self.home))
        self.assertIn('not sharing', self.run_cli('status')[1])
        record.unlink()
        self.assertIn('not sharing', self.run_cli('status')[1])

    def test_status_says_whether_a_hosted_chat_can_reach_this_home(self):
        """"Why didn't my link get saved?" starts with local-only versus shared."""
        self.assertIn('Hosted chat NOT reachable', self.run_cli('status')[1])
        import threading
        from lectic_mcp import serve_http
        httpd = serve_http(self.base, port=0, announce=None)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close); self.addCleanup(httpd.shutdown)
        local = f'http://127.0.0.1:{httpd.server_address[1]}'
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / 'share-link.json').write_text(
            json.dumps({'link': local + '/t/secret/mcp', 'local': local, 'started_at': 'now'}), encoding='utf-8')
        self.assertIn('Hosted chat reachable', self.run_cli('status')[1])

    def test_share_explains_the_missing_tunnel_and_accepts_a_public_address(self):
        code, out = self.run_cli('share', '--port', '0')
        self.assertEqual(code, 1); self.assertIn('winget install Cloudflare.cloudflared', out); self.assertIn('brew install cloudflared', out)
        with patch('cli.time.sleep', side_effect=KeyboardInterrupt):
            code, out = self.run_cli('share', '--port', '0', '--public', 'https://lectic.example.com')
        self.assertEqual(code, 0); self.assertIn('https://lectic.example.com/t/', out)

    def test_connect_points_assistants_at_a_hosted_lectic_and_setup_switches_back(self):
        (self.user / '.claude.json').write_text('{}', encoding='utf-8')
        (self.user / '.codex').mkdir()
        (self.user / '.codex/config.toml').write_text('model = "gpt-5"\n[mcp_servers.other]\ncommand = "x"\n', encoding='utf-8')
        import threading
        from lectic_mcp import serve_http, ensure_token
        httpd = serve_http(self.base, port=0, announce=None)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        link = f'http://127.0.0.1:{httpd.server_address[1]}/t/{ensure_token(self.home)}/mcp'
        code, out = self.run_cli('connect', link)
        self.assertEqual(code, 0); self.assertIn('Claude Code  connected', out)
        self.assertEqual(json.loads((self.user / '.claude.json').read_text(encoding='utf-8'))['mcpServers']['lectic'], {'type': 'http', 'url': link})
        codex = (self.user / '.codex/config.toml').read_text(encoding='utf-8')
        self.assertIn('url = ' + json.dumps(link), codex); self.assertIn('[mcp_servers.other]', codex); self.assertNotIn('"serve"', codex)
        self.assertEqual(self.run_cli('setup', '--yes')[0], 0)
        codex = (self.user / '.codex/config.toml').read_text(encoding='utf-8')
        self.assertNotIn(link, codex); self.assertIn('"serve"', codex)
        self.assertEqual(codex.count('[mcp_servers.lectic]'), 1); self.assertIn('[mcp_servers.other]', codex); self.assertIn('command = "x"', codex)
        self.assertEqual(json.loads((self.user / '.claude.json').read_text(encoding='utf-8'))['mcpServers']['lectic']['type'], 'stdio')
        self.assertEqual(self.run_cli('connect')[0], 2)

    def test_status_reports_home_connections_and_server_health(self):
        code, out = self.run_cli('status')
        self.assertEqual(code, 0)
        for line in ('Python', 'Knowledge', 'Collections 0', 'Claude Code not connected', 'Codex       not connected', 'Server      ok'):
            self.assertIn(line, out)
        self.assertTrue('waykit setup' in out or 'lectic setup' in out)
        self.assertEqual(self.run_cli()[1], out)  # bare `lectic` is status
        self.assertEqual(self.run_cli('nonsense')[0], 2)

    def test_try_explains_the_reusable_value_of_the_starter(self):
        starter = SimpleNamespace(try_starter=lambda project: {
            'first_result': 'review found one missing check',
            'second_result': 'checklist applied to a new plan',
            'reuse': {'reused_units': ['one', 'two', 'three']},
            'next_prompt': 'Use my Debugging Starter to review this debugging plan: [paste your own plan]',
        })
        with patch.dict(sys.modules, {'starter': starter}):
            code, out = self.run_cli('try')
        self.assertEqual(code, 0)
        self.assertIn('Input:', out)
        self.assertIn('Output:', out)
        self.assertIn('Reuse:   3 saved knowledge units were applied again', out)
        self.assertIn('First use:', out)
        self.assertIn('Second use:', out)

    def test_missing_python_dependency_is_actionable(self):
        missing = ModuleNotFoundError("No module named 'cryptography'", name='cryptography')
        with patch('cli.status', side_effect=missing):
            code, out = self.run_cli('status')
        self.assertEqual(code, 1)
        self.assertIn('Python package `cryptography`', out)
        self.assertIn('python -m pip install --upgrade lectic', out)


if __name__ == '__main__':
    unittest.main()
