"""Private-library round trips with real Git and an isolated bare remote."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import github_library as ghlib
from ec import Invalid, read, write
from collection_store import Library


class GitHubLibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        remote = self.root / 'private.git'
        subprocess.run(['git', 'init', '--bare', '-q', str(remote)], check=True)
        self.repo = 'example/waykit-library'
        self.first, self.second = self.root / 'first', self.root / 'second'
        original = ghlib.run

        def transport(args, *pos, **kw):
            if args[0] == 'gh':
                self.assertEqual(args[1:3], ['repo', 'view'])
                return subprocess.CompletedProcess(args, 0, b'{}', b'')
            return original(args, *pos, **kw)
        for mock in (patch.object(ghlib, 'private_url', return_value=str(remote)), patch.object(ghlib, 'run', transport)):
            mock.start()
            self.addCleanup(mock.stop)
        data = self.root / 'lessons'
        data.mkdir()
        (data / 'lesson.txt').write_text('Preserve the first source.', encoding='utf-8')
        lib = Library('.', home=self.first)
        lib.archive(input=data, name='Selected')
        lib.archive(name='Local only')
        write(self.first / 'server.json', {'secret': 'local'})
        self.assertEqual(ghlib.initialize(self.first, self.repo, ['Selected'], 'create', True)['status'], 'synced')
        self.assertEqual(ghlib.initialize(self.second, self.repo, [], 'connect')['status'], 'synced')

    def test_selected_only_offline_retry_and_two_way_conflict(self):
        a, b = ghlib.folder(self.first), ghlib.folder(self.second)
        self.assertEqual([e['name'] for e in Library('.', home=b).index['collections']], ['Selected'])
        self.assertFalse((b / 'server.json').exists())
        self.assertEqual(next(b.rglob('*.txt')).read_text(), 'Preserve the first source.')
        # Use a library path tracked by both devices.
        af, bf = a / 'custom_relationships.json', b / 'custom_relationships.json'
        write(bf, {'relationships': [], 'suppressed': []})
        with patch.object(ghlib, 'private_url', side_effect=Invalid('offline')):
            self.assertEqual(ghlib.sync(b)['status'], 'pending')
        self.assertEqual(ghlib.sync(b)['status'], 'synced')
        self.assertEqual(ghlib.sync(a)['status'], 'synced')
        self.assertEqual(read(af), read(bf))
        write(af, {'version': 'first'})
        write(bf, {'version': 'second'})
        self.assertEqual(ghlib.sync(a)['status'], 'synced')
        self.assertEqual(ghlib.sync(b)['status'], 'conflict')
        self.assertEqual(read(bf)['version'], 'second')
        incoming = ghlib.git(b, 'show', 'refs/waykit/incoming:custom_relationships.json')
        self.assertEqual(json.loads(incoming.stdout)['version'], 'first')

    def test_nonprivate_repository_is_refused(self):
        with patch.object(ghlib, 'run', return_value=subprocess.CompletedProcess([], 0, b'{"visibility":"PUBLIC","nameWithOwner":"example/waykit-library"}')):
            with self.assertRaises(Invalid):
                # Test the actual visibility check outside the transport fixture.
                self.private_check(self.repo)

    private_check = staticmethod(ghlib.private_url)
