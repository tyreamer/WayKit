"""Shared, persistent organization decisions for local and account-scoped MCP."""
from ec import read, require, write
from library_relationships import edge_key
from collection_store import Library
from store import home_transaction

KINDS = {'related_to', 'specializes', 'part_of', 'useful_with', 'derived_from',
         'supersedes', 'contradicts', 'personal_preference_relevant_to', 'learned_from'}
HIERARCHY = {'part_of', 'specializes'}
POLICY = ('Inspect the saved material when preparing a pack. Record meaningful connections with a '
          'specific reason and honor user corrections. Ask only when a substantive assumption is unclear.')


def decisions(root):
    path = root / 'custom_relationships.json'
    data = read(path) if path.is_file() else {}
    return {'relationships': data.get('relationships', []), 'suppressed': data.get('suppressed', [])}


def _acyclic(relationships):
    edges = {}
    for r in relationships:
        if r['kind'] in HIERARCHY:
            edges.setdefault(r['from'], set()).add(r['to'])
    visiting, done = set(), set()
    def visit(node):
        require(node not in visiting, 'A collection cannot become its own ancestor')
        if node in done:
            return
        visiting.add(node)
        for parent in edges.get(node, ()):
            visit(parent)
        visiting.remove(node)
        done.add(node)
    for node in edges:
        visit(node)


@home_transaction
def organize(project='.', *, action='infer', source_collection=None, target_collection=None,
             relationship=None, reason=None, home=None):
    from intelligence import knowledge_graph, explain_collection, tokens
    require(action in {'infer', 'link', 'unlink', 'explain'}, 'Unknown organization action')
    library = Library(project, home=home)
    def resolve(selector):
        require(selector, 'A collection is required')
        found = library.resolve(selector)
        require(found is not None, 'Collection not found: ' + selector)
        require(not found[1].get('archived'), 'Restore the collection before organizing it')
        return found[1]
    if action == 'explain':
        resolve(source_collection)
        return explain_collection(project, source_collection, home=library.root)
    if action == 'infer':
        return {**knowledge_graph(project, home=library.root), 'phase': 'organized', 'agent_guidance': POLICY}
    source, target = resolve(source_collection), resolve(target_collection)
    require(source['collection_id'] != target['collection_id'], 'A collection cannot link to itself')
    require(relationship in KINDS or (action == 'unlink' and relationship is None), 'Unknown relationship kind')
    data = decisions(library.root)
    a, b = source['collection_id'], target['collection_id']
    def matches(r):
        if relationship is None:
            return {r['from'], r['to']} == {a, b}
        return edge_key(r['from'], r['to'], r['kind']) == edge_key(a, b, relationship)

    if action == 'unlink':
        data['relationships'] = [r for r in data['relationships'] if not matches(r)]
        directions = [(a, b)] if relationship else [(a, b), (b, a)]
        for source_id, target_id in directions:
            for kind in ([relationship] if relationship else sorted(KINDS)):
                entry = {'from': source_id, 'to': target_id, 'kind': kind}
                if entry not in data['suppressed']:
                    data['suppressed'].append(entry)
    else:
        require(reason and reason.strip(), 'Explain why these collections are related')
        rel = {'from': a, 'to': b, 'kind': relationship, 'reason': reason.strip(),
               'shared_topics': sorted(tokens(source['name']) & tokens(target['name'])),
               'evidence': [{'collection_id': a}, {'collection_id': b}]}
        # Treat guesses as provisional; prevent cycles through saved or inferred ancestry.
        graph = knowledge_graph(project, home=library.root)
        other = [r for r in graph['relationships'] if frozenset((r['from'], r['to'])) != frozenset((a, b))]
        _acyclic(other + [rel])
        data['relationships'] = [r for r in data['relationships'] if not matches(r)] + [rel]
        _acyclic(data['relationships'])
        data['suppressed'] = [r for r in data['suppressed'] if not matches(r)]
    write(library.root / 'custom_relationships.json', data)
    return {'action': 'linked' if action == 'link' else 'unlinked',
            'relationship': rel if action == 'link' else None,
            'message': f"{source['name']} → {target['name']}: {action}",
            'graph_id': knowledge_graph(project, home=library.root)['graph_id']}
