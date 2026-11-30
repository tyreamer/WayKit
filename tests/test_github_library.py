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
        state = ghlib.sync(b)
        self.assertEqual(state['status'], 'synced', state)
        state = ghlib.sync(a)
        self.assertEqual(state['status'], 'synced', state)
        self.assertEqual(read(af), read(bf))
        write(af, {'version': 'first'})
        write(bf, {'version': 'second'})
        state = ghlib.sync(a)
        self.assertEqual(state['status'], 'synced', state)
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

    def test_catalog_follows_saves_and_preserves_user_text(self):
        a, b = ghlib.folder(self.first), ghlib.folder(self.second)
        page = a / 'README.md'
        original = page.read_text(encoding='utf-8')
        self.assertIn('[Selected](collections/', original)
        self.assertNotIn('Local only', original)
        page.write_text(original + '\nMy custom notes.\n', encoding='utf-8')
        lib = Library('.', home=a)
        folder, record = lib.archive(name='A [new] | collection')
        record['builds'] = ['build-example']
        write(folder / 'collection.json', record)
        d = folder / 'builds/build-example'
        write(d / 'manifest.json', {'source_revision': record['active_revision']})
        (d / 'method.md').write_text('# My method\n', encoding='utf-8')
        d = a / 'exports/build-example/example'
        d.mkdir(parents=True)
        (d / 'SKILL.md').write_text('# Skill\n', encoding='utf-8')
        state = ghlib.sync(a)
        self.assertEqual(state['status'], 'synced', state)
        first = ghlib.sync(b)
        remote = (b / 'README.md').read_text(encoding='utf-8')
        self.assertIn(r'A \[new\] &#124; collection', remote)
        self.assertIn('[My method](', remote)
        self.assertIn('[Open agent skill](exports/build-example/example/SKILL.md)', remote)
        self.assertIn('My custom notes.', remote)
        self.assertEqual(first['revision'], ghlib.sync(b)['revision'])

    def test_empty_and_existing_readmes(self):
        home = self.root / 'empty'
        home.mkdir()
        page = home / 'README.md'
        page.write_bytes(b'# My recipes\r\n\r\nKeep these instructions.\r\n')
        self.assertTrue(ghlib.refresh_catalog(home, self.repo))
        data = page.read_bytes()
        self.assertIn(b'first collection', data)
        self.assertIn(b'Keep these instructions.\r\n', data)
        self.assertFalse(ghlib.refresh_catalog(home, self.repo))

    def test_related_pack_navigation_round_trip_and_correction(self):
        from intelligence import knowledge_graph
        from organization import organize
        home, other = ghlib.folder(self.first), ghlib.folder(self.second)
        library = Library('.', home=home)
        a, first = library.archive(name='Coastal Tides Spring')
        b, second = library.archive(name='Coastal Tides Autumn')
        library.archive(name='Storytelling')
        graph = knowledge_graph(home, home=home)
        self.assertEqual([r['kind'] for r in graph['relationships']], ['related_to'])
        (a / 'README.md').write_text('# My field notes\n', encoding='utf-8')
        def change(action, src, dst, **kwargs):
            return organize(home, home=home, action=action, source_collection=src['name'],
                            target_collection=dst['name'], **kwargs)
        change('link', first, second, relationship='useful_with', reason='Compare the tide tables.')
        self.assertEqual(ghlib.sync(home)['status'], 'synced')
        self.assertEqual(ghlib.sync(other)['status'], 'synced')
        page = (other / 'README.md').read_text(encoding='utf-8')
        self.assertIn('---|use together|', page)
        self.assertIn('Compare the tide tables.', page)
        self.assertEqual(page.count('---|use together|'), 1)
        for folder in (a, b):
            pack = (other / folder.relative_to(home) / 'README.md').read_text(encoding='utf-8')
            anchor = pack.split('../../README.md#')[1].split(')')[0]
            self.assertIn(f'id="{anchor}"', page)
        self.assertIn('My field notes', (a / 'README.md').read_text(encoding='utf-8'))
        change('unlink', second, first)
        self.assertEqual(ghlib.sync(home)['status'], 'synced')
        self.assertNotIn('```mermaid', (home / 'README.md').read_text(encoding='utf-8'))
        self.assertNotIn('Compare the tide tables.', (home / 'README.md').read_text(encoding='utf-8'))
        self.assertFalse(ghlib.refresh_catalog(home, self.repo))

    def test_graph_escapes_labels_and_bounds_only_the_diagram(self):
        from library_relationships import signals
        packs = {str(n): signals(f'Pack {n}', []) for n in range(24)}
        packs['0']['name'] = 'X"]\nclick p1 "bad"'
        links = {cid: f'[Pack {cid}](collections/{cid})' for cid in packs}
        anchors = {cid: 'related-' + cid for cid in packs}
        edges = [{'from': '0', 'to': str(i), 'kind': 'useful_with', 'reason': 'Use together.'}
                 for i in range(1, 24)]
        page = ghlib.graph_section(packs, links, edges, anchors)
        self.assertIn('16 of 23', page)
        self.assertEqual(16, page.count('---|use together|'))
        self.assertNotIn('\nclick', page)
        self.assertIn('id="related-23"', page)
