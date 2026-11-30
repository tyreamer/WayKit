"""A private GitHub repository as the upstream for a dedicated WayKit home."""
import argparse
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import quote

from collection_store import Library
from ec import Invalid, fingerprint, read, require, safe_child, write
from home_archive import portable
from library_relationships import SYMMETRIC, relationships, signals
from privacy import require_shareable
from store import LocalStore


MARKER = 'waykit-library.json'
FORMAT = {'format': 'waykit-personal-library', 'version': 1}
REPOSITORY = re.compile(r'[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*')


def folder(base):
    return Path(base) / '.github-library' / 'home'


def run(args, cwd=None, data=None, check=True):
    try:
        result = subprocess.run(args, cwd=cwd, input=data, capture_output=True, timeout=60,
                                env={**os.environ, 'GH_PROMPT_DISABLED': '1', 'GIT_TERMINAL_PROMPT': '0'})
    except subprocess.TimeoutExpired as exc:
        raise Invalid('GitHub did not respond in time; local changes are preserved') from exc
    if check and result.returncode:
        raise Invalid(result.stderr.decode('utf-8', 'replace').strip() or 'GitHub library operation failed')
    return result


def git(home, *args, **kwargs):
    return run(['git', '-c', 'core.autocrlf=false', '-c', 'core.longpaths=true',
                '-c', 'core.hooksPath=' + os.devnull, '-c', 'credential.helper=',
                '-c', 'credential.helper=!gh auth git-credential',
                '-c', 'user.name=WayKit', '-c', 'user.email=waykit@localhost',
                '-c', 'commit.gpgSign=false', *args], cwd=home, **kwargs)


def lines(raw):
    return [name.decode('utf-8') for name in raw.split(b'\0') if name]


def checked_name(repo):
    require(isinstance(repo, str) and REPOSITORY.fullmatch(repo), 'Use a GitHub repository name such as owner/waykit-library')
    return repo


def private_url(repo):
    checked_name(repo)
    info = json.loads(run(['gh', 'repo', 'view', repo, '--json', 'visibility,nameWithOwner']).stdout)
    require(info['visibility'] == 'PRIVATE' and info['nameWithOwner'].lower() == repo.lower(),
            'Choose a private GitHub repository owned by the expected account')
    return 'https://github.com/' + repo + '.git'


def allowed(home, name):
    if name not in (MARKER, 'README.md', 'custom_relationships.json') and not portable(name):
        return False
    target = safe_child(home, name)
    require_shareable(target, home)
    require(not any(p.is_symlink() for p in [home / name, *(home / name).parents] if p != home and home in p.parents),
            'Library files must be regular files: ' + name)
    return True


def snapshot(home):
    # Ignore runtime files even if a broad global ignore or an unrelated file exists.
    require(read(home / MARKER) == FORMAT, 'The local WayKit library format marker was changed')
    raw = git(home, 'ls-files', '--modified', '--deleted', '--others', '-z').stdout
    paths = sorted({p for p in lines(raw) if allowed(home, p)})
    if paths:
        git(home, '--literal-pathspecs', 'add', '-f', '-A', '--pathspec-from-file=-', '--pathspec-file-nul',
            data=b''.join(p.encode() + b'\0' for p in paths))
    changed = git(home, 'diff', '--cached', '--name-only', '-z').stdout
    if changed:
        require(all(allowed(home, p) for p in lines(changed)), 'A staged file is outside the portable library')
        git(home, 'commit', '-q', '-m', 'Save WayKit library changes')


def inspect_tree(home, revision):
    marker = git(home, 'show', revision + ':' + MARKER, check=False)
    require(marker.returncode == 0 and json.loads(marker.stdout) == FORMAT,
            'This repository does not contain a supported WayKit library')
    for entry in git(home, 'ls-tree', '-rz', revision).stdout.split(b'\0'):
        if entry:
            meta, name = entry.split(b'\t', 1)
            require(meta.split()[0] in (b'100644', b'100755') and allowed(home, name.decode()),
                    'Repository contains files outside the portable WayKit format')


def sync(home):
    """Checkpoint offline edits first. Fast-forward only; divergent histories stay intact."""
    home = Path(home)
    binding = home.parent / 'binding.json'
    if home.name != 'home' or home.parent.name != '.github-library' or not binding.is_file():
        return None
    try:
        with LocalStore(home).transaction('knowledge', reentrant=True):
            repo = read(binding)['repository']
            snapshot(home)
            url = private_url(repo)
            git(home, 'fetch', '-q', '--no-tags', url, 'refs/heads/main')
            result = reconcile(home, url, repo)
            write(home.parent / 'last-sync.json', result)
            return result
    except (ValueError, OSError, KeyError) as exc:
        result = {'status': 'pending', 'detail': str(exc)}
        write(home.parent / 'last-sync.json', result)
        return result


def last_sync(home):
    if home.name == 'home' and home.parent.name == '.github-library':
        state = home.parent / 'last-sync.json'
        if state.is_file():
            return read(state)
        if (home.parent / 'binding.json').is_file():
            return {'status': 'connected', **read(home.parent / 'binding.json')}
    return None


def reconcile(home, url, repo):
    remote = git(home, 'rev-parse', 'FETCH_HEAD').stdout.strip().decode()
    local = git(home, 'rev-parse', 'HEAD').stdout.strip().decode()
    if local != remote:
        inspect_tree(home, remote)
        if git(home, 'merge-base', '--is-ancestor', local, remote, check=False).returncode == 0:
            git(home, 'merge', '--ff-only', remote)
        elif git(home, 'merge-base', '--is-ancestor', remote, local, check=False).returncode != 0:
            if git(home, 'diff', '--quiet', remote, local, check=False).returncode == 0:
                # Two upgraded devices can generate exactly the same catalog independently.
                git(home, 'merge', '--no-edit', remote)
            else:
                git(home, 'update-ref', 'refs/waykit/incoming', remote)
                return {'status': 'conflict', 'repository': repo,
                        'detail': 'Both copies changed. Local HEAD and the incoming revision (refs/waykit/incoming) are preserved. Review and merge them before syncing again.'}
    if refresh_catalog(home, repo):
        snapshot(home)
    if git(home, 'rev-parse', 'HEAD').stdout.strip().decode() != remote:
        git(home, 'push', '-q', url, 'HEAD:refs/heads/main')
    return {'status': 'synced', 'repository': repo,
            'revision': git(home, 'rev-parse', '--short', 'HEAD').stdout.decode().strip()}


def selected_files(base, entries):
    ids = {e['collection_id'] for e in entries}
    files = set()
    def include(relative):
        path = safe_child(base, relative)
        for p in (path.rglob('*') if path.is_dir() else [path]):
            name = p.relative_to(base).as_posix()
            if p.is_file() and allowed(base, name):
                files.add(name)

    for entry in entries:
        include(entry['path'])
        record = read(safe_child(base, entry['path']) / 'collection.json')
        for build in record['builds']:
            include('exports/' + build)
    urls = set()
    for path in (base / 'capture/state').glob('*.json'):
        state = read(path)
        membership = set(state['collection_ids'])
        if not membership or not membership <= ids:
            continue
        include('capture/state/' + path.name)
        include('capture/records/' + path.name)
        for aid in state['annotation_ids']:
            include('capture/annotations/' + aid + '.json')
        for sid in state['source_ids']:
            include('capture/sources/' + sid)
        for blob in state['attachment_blobs']:
            include(LocalStore(base).blob_path(blob['blob_hash']).relative_to(base).as_posix())
        url = (state.get('retrieval') or {}).get('canonical_url')
        if url:
            urls.add(url)
    for path in (base / 'capture/retrievals').glob('*.json'):
        item = read(path)
        if item.get('canonical_url') in urls:
            include(path.relative_to(base).as_posix())
            for record in item['records']:
                include(LocalStore(base).blob_path(record['blob_hash']).relative_to(base).as_posix())
    # Compiled sources are self-contained. Bring their canonical blobs when present.
    for name in list(files):
        if '/sources/' in name and Path(name).name.startswith('src-') and name.endswith('.json'):
            blob = read(base / name).get('content_hash')
            if blob:
                include(LocalStore(base).blob_path(blob).relative_to(base).as_posix())
    return sorted(files)


def initialize(base, repo, names, action, yes=False):
    checked_name(repo)
    base = Path(base).resolve()
    home = folder(base)
    bind = home.parent / 'binding.json'
    if bind.exists():
        require(read(bind)['repository'].lower() == repo.lower(), 'This device is already connected to another library')
        (home.parent / 'local-only').unlink(missing_ok=True)
        return sync(home)
    library = Library('.', home=base)
    names = {name.casefold() for name in names}
    entries = [e for e in library.index['collections'] if e['name'].casefold() in names]
    require(len(entries) == len(names), 'One or more selected collections were not found')
    require(action == 'create' or not entries, 'Select collections when creating a library')
    with LocalStore(base).transaction('knowledge', reentrant=True):
        files = selected_files(base, entries) if action == 'create' else []
        if action == 'create':
            print(f'Private repository: {repo}. Selected: ' + (', '.join(e['name'] for e in entries) or '(empty library)'))
            print(f'{len(files)} portable files including saved originals and builds. Other collections stay on this device.')
            if not yes and input('Create this private library and upload the selection? [y/N] ').lower() not in ('y', 'yes'):
                return {'status': 'cancelled'}
        home.mkdir(parents=True, exist_ok=True)
        attempt = home.parent / 'setup.json'
        if attempt.exists():
            require(read(attempt) == {'repository': repo, 'action': action, 'names': sorted(names)},
                    'An interrupted setup exists for a different selection or repository')
        else:
            require(not any(home.iterdir()), 'The library destination is already in use')
            write(attempt, {'repository': repo, 'action': action, 'names': sorted(names)})
        git(home, 'init', '-q', '-b', 'main')
        if action == 'create':
            # Resume an interrupted creation only for an empty or identical private remote.
            existing = run(['gh', 'repo', 'view', repo, '--json', 'nameWithOwner'], check=False)
            if existing.returncode:
                run(['gh', 'repo', 'create', repo, '--private'])
            url = private_url(repo)
            write(home / MARKER, FORMAT)
            for name in files:
                dest = safe_child(home, name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(base / name, dest)
            write(home / 'library.json', {'schema_version': library.index['schema_version'], 'collections': entries, 'active_collection': None})
            relationships = base / 'custom_relationships.json'
            if relationships.is_file():
                selected = {e['collection_id'] for e in entries}
                rows = {k: [r for r in v if {r['from'], r['to']} <= selected]
                        for k, v in read(relationships).items() if isinstance(v, list)}
                if any(rows.values()):
                    write(home / relationships.name, rows)
            refresh_catalog(home, repo)
            snapshot(home)
            heads = git(home, 'ls-remote', '--heads', url).stdout.splitlines()
            ours = git(home, 'rev-parse', 'HEAD').stdout.strip()
            require(not heads or heads == [ours + b'\trefs/heads/main'], 'Repository already has content; use connect for an existing library')
            git(home, 'push', '-q', url, 'HEAD:refs/heads/main')
        else:
            url = private_url(repo)
            git(home, 'fetch', '-q', '--no-tags', url, 'refs/heads/main')
            inspect_tree(home, 'FETCH_HEAD')
            git(home, 'checkout', '-q', '-B', 'main', 'FETCH_HEAD')
        Library('.', home=home)
        write(bind, {'repository': repo})
        if action == 'connect':
            return {**sync(home), 'home': str(home)}
        return {'status': 'synced', 'repository': repo, 'home': str(home)}


def write_readme(home, repo):
    path = home / 'README.md'
    if not path.exists():
        path.write_text(
            '# My WayKit library\n\n'
            'This private repository holds the knowledge shared by my devices. '
            'The [collection index](library.json) lists my collections and their folders.\n\n'
            '## Connect another computer\n\n'
            'On the other computer, sign in to GitHub with an account that can write to this repository. '
            'Ask your local assistant:\n\n'
            f'> Install WayKit with GitHub library support, connect it to my existing private library '
            f'{repo}, and show me the collections it finds.\n\n'
            'Restart the assistant after setup. To share one collection with someone else, '
            'ask your assistant to export that collection as a WayKit pack.\n', encoding='utf-8')


CATALOG_START = '<!-- waykit:catalog:start -->'
CATALOG_END = '<!-- waykit:catalog:end -->'


def markdown_text(value):
    name = html.escape(' '.join(value.split()), quote=False)
    return re.sub(r'([\\`*_\[\]~])', r'\\\1', name).replace('|', '&#124;')


def catalog_link(home, path, label):
    name = markdown_text(label)
    target = quote(path.relative_to(home).as_posix(), safe='/')
    return f'[{name}]({target})'


def collection_links(home, folder, record):
    method = skill = None
    for build in reversed(record.get('builds', [])):
        directory = safe_child(folder, 'builds/' + build)
        manifest = directory / 'manifest.json'
        if not manifest.is_file() or read(manifest).get('source_revision') != record.get('active_revision'):
            continue
        path = directory / 'method.md'
        if not method and path.is_file() and allowed(home, path.relative_to(home).as_posix()):
            with path.open(encoding='utf-8') as handle:
                title = handle.readline().strip().removeprefix('# ').strip()
            method = catalog_link(home, path, title or 'Read method')
        if not skill:
            export = safe_child(home, 'exports/' + build)
            for path in sorted(export.glob('*/SKILL.md')):
                if path.is_file() and allowed(home, path.relative_to(home).as_posix()):
                    skill = catalog_link(home, path, 'Open agent skill')
                    break
        if method and skill:
            break
    return ' · '.join(link for link in (method, skill) if link) or '—'


def marked_section(text, start_marker, end_marker, block, heading, after=None):
    newline = '\r\n' if '\r\n' in text else '\n'
    block = block.replace('\n', newline)
    if start_marker in text or end_marker in text:
        if text.count(start_marker) != 1 or text.count(end_marker) != 1 or text.index(start_marker) > text.index(end_marker):
            return text
        return text[:text.index(start_marker)] + block + text[text.index(end_marker) + len(end_marker):]
    existing = re.search('^' + re.escape(heading) + r'[ \t]*\r?$', text, re.M)
    first_title = re.match(r'^# [^\n]*\n', text)
    if existing:
        position = existing.end()
    elif after and after in text:
        position = text.index(after) + len(after)
    else:
        position = first_title.end() if first_title else 0
    section = block if existing else heading + newline * 2 + block
    return text[:position] + newline * 2 + section + newline * 2 + text[position:]


def write_changed(path, updated, original):
    raw = updated.encode('utf-8')
    if raw == original:
        return False
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(raw)
        temp = Path(out.name)
    temp.replace(path)
    return True


EDGE_LABELS = {'useful_with': 'use together', 'related_to': 'related', 'contradicts': 'contradicts',
               'specializes': 'specializes', 'part_of': 'part of', 'learned_from': 'learned from',
               'derived_from': 'derived from', 'supersedes': 'supersedes',
               'personal_preference_relevant_to': 'preferences for'}
GRAPH_START = '<!-- waykit:graph:start -->'
GRAPH_END = '<!-- waykit:graph:end -->'
GRAPH_LIMIT = 16


def mermaid_name(name):
    # Numeric entities keep user text out of Mermaid syntax, directives and HTML.
    return ''.join(c if c.isalnum() or c in ' -' else f'#{ord(c)};' for c in ' '.join(name.split()))


def graph_section(packs, links, edges, anchors):
    if not edges:
        return 'Related packs will appear here when WayKit finds a connection.'
    shown = edges[:GRAPH_LIMIT]
    connected = {r[k] for r in shown for k in ('from', 'to')}
    nodes = [cid for cid in packs if cid in connected or len(packs) <= GRAPH_LIMIT]
    ids = {cid: f'p{i}' for i, cid in enumerate(nodes)}
    diagram = ['```mermaid', 'flowchart LR', '    accTitle: Related WayKit packs']
    for cid in nodes:
        diagram.append(f'    {ids[cid]}["{mermaid_name(packs[cid]["name"])}"]')
    neighbors = {cid: [] for cid in packs}
    for i, edge in enumerate(edges):
        a, b, kind = edge['from'], edge['to'], edge['kind']
        if i < GRAPH_LIMIT:
            arrow = '---' if kind in SYMMETRIC else '-->'
            diagram.append(f'    {ids[a]} {arrow}|{EDGE_LABELS[kind]}| {ids[b]}')
        reason = markdown_text(edge['reason'])
        neighbors[a].append(f'{links[b]} — {reason}')
        neighbors[b].append(f'{links[a]} — {reason}')
    diagram.append('```')
    if len(edges) > GRAPH_LIMIT:
        diagram += ['', f'The diagram shows {GRAPH_LIMIT} of {len(edges)} connections. The table includes them all.']
    diagram += ['', '| From this pack | Related packs |', '| --- | --- |']
    for cid, choices in neighbors.items():
        if choices:
            diagram.append(f'| <a id="{anchors[cid]}"></a>{links[cid]} | ' + '<br>'.join(choices) + ' |')
    return '\n'.join(diagram)


def refresh_catalog(home, repo):
    """Refresh GitHub navigation using compact source indexes from this library."""
    home = home.resolve()
    path = home / 'README.md'
    allowed(home, 'README.md')
    write_readme(home, repo)
    original = path.read_bytes()
    text = original.decode('utf-8')
    entries = sorted(Library('.', home=home).index['collections'], key=lambda e: e['name'].casefold())
    rows = ['| Collection | Start here |', '| --- | --- |']
    packs, links, folders, anchors = {}, {}, {}, {}
    for entry in entries:
        cid = entry['collection_id']
        folder = safe_child(home, entry['path'])
        record = read(folder / 'collection.json')
        links[cid] = catalog_link(home, folder, entry['name'])
        rows.append(f"| {links[cid]} | {collection_links(home, folder, record)} |")
        folders[cid] = folder
        if not record.get('archived'):
            corpus = read(Library.run(folder, record) / 'corpus.json')
            packs[cid] = signals(entry['name'], (s['source_id'] for s in corpus['sources']))
            anchors[cid] = 'related-' + fingerprint(cid)[:16]
    contents = '\n'.join(rows) if entries else 'Save something to your first collection and it will appear here.'
    text = marked_section(text, CATALOG_START, CATALOG_END, f'{CATALOG_START}\n{contents}\n{CATALOG_END}',
                          '## Browse the collections')
    allowed(home, 'custom_relationships.json')
    edges = relationships(home, packs)
    contents = graph_section(packs, links, edges, anchors)
    text = marked_section(text, GRAPH_START, GRAPH_END, f'{GRAPH_START}\n{contents}\n{GRAPH_END}',
                          '## Related packs', after=CATALOG_END)
    changed = write_changed(path, text, original)
    connected = {e[k] for e in edges for k in ('from', 'to')}
    for cid, folder in folders.items():
        # A pack can be exported alone. Keep neighboring names and reasons in the library index.
        page = folder / 'README.md'
        allowed(home, page.relative_to(home).as_posix())
        original = page.read_bytes() if page.exists() else b''
        start, end = '<!-- waykit:neighbors:start -->', '<!-- waykit:neighbors:end -->'
        if cid not in connected and start.encode() not in original:
            continue
        base = original.decode('utf-8') or '# ' + markdown_text(packs[cid]['name']) + '\n'
        anchor = anchors[cid] if cid in connected else 'related-packs'
        index = quote(os.path.relpath(path, folder).replace(os.sep, '/'), safe='/')
        body = f'{start}\n[Explore related packs in this library]({index}#{anchor})\n{end}'
        changed = write_changed(page, marked_section(base, start, end, body, '## Related packs'), original) or changed
    return changed


def command(base, argv):
    parser = argparse.ArgumentParser(prog='waykit library')
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('create', 'connect'):
        p = sub.add_parser(action)
        p.add_argument('repository', help='owner/private-repository')
        if action == 'create':
            p.add_argument('--collection', action='append', default=[])
            p.add_argument('--yes', action='store_true')
    sub.add_parser('sync')
    sub.add_parser('use-local', help='switch back to the original local library, preserving both libraries')
    args = parser.parse_args(argv)
    if args.action == 'use-local':
        parent = folder(base).parent
        require((parent / 'binding.json').is_file(), 'This device has no connected GitHub library')
        (parent / 'local-only').touch()
        print('Using the original local library. Connect to the same repository to switch back.')
        return 0
    if args.action == 'sync':
        result = sync(folder(base))
        require(result, 'This device has no connected GitHub library')
    else:
        result = initialize(base, args.repository, getattr(args, 'collection', []), args.action, getattr(args, 'yes', False))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] == 'synced' else 1
