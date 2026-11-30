"""Pack relationships shared by agent tools and the private GitHub catalog."""
from itertools import combinations
import re

from ec import read


SYMMETRIC = {'related_to', 'useful_with', 'contradicts'}
GENERIC = set('a an and as at by for from in into my of on our the to with personal preferences '
              'pack kit guide strategy strategies notes video videos game games tips collection'.split())


def subject_words(name):
    return set(re.findall(r'[^\W_]+', name.casefold())) - GENERIC


def signals(name, sources):
    return {'name': name, 'words': subject_words(name), 'sources': set(sources),
            'personal': bool(re.search(r'^(my|personal|our)\b|\bpreferences\b', name, re.I))}


def inferred_pair(a, b, left, right):
    shared = left['words'] & right['words']
    same_sources = left['sources'] & right['sources']
    if shared and left['personal'] != right['personal']:
        if right['personal']:
            a, b, left, right = b, a, right, left
        kind = 'personal_preference_relevant_to'
        reason = f"{left['name']} supplies preferences for {right['name']}."
    elif shared and (left['words'] < right['words'] or right['words'] < left['words']):
        if left['words'] < right['words']:
            a, b, left, right = b, a, right, left
        kind = 'specializes'
        reason = f"{left['name']} covers a narrower subject within {right['name']}."
    elif same_sources or len(shared) >= 2:
        kind = 'related_to'
        reason = ('These packs include the same saved source.' if same_sources else
                  'Their titles share these subject terms: ' + ', '.join(sorted(shared)) + '.')
    else:
        return None
    evidence = [{'collection_id': a}, {'collection_id': b}]
    if same_sources:
        evidence.append({'source_id': min(same_sources)})
    return {'from': a, 'to': b, 'kind': kind, 'reason': reason,
            'shared_topics': sorted(shared), 'evidence': evidence}


def edge_key(a, b, kind):
    if kind in SYMMETRIC and a > b:
        a, b = b, a
    return a, b, kind


def relationships(root, packs):
    path = root / 'custom_relationships.json'
    decisions = read(path) if path.is_file() else {}
    saved = [r for r in decisions.get('relationships', []) if r['from'] in packs and r['to'] in packs]
    pairs = {frozenset((r['from'], r['to'])) for r in saved}
    suppressed = {edge_key(r['from'], r['to'], r['kind']) for r in decisions.get('suppressed', [])}
    fields = ('from', 'to', 'kind', 'reason', 'shared_topics', 'evidence')
    result = {edge_key(r['from'], r['to'], r['kind']): {k: r[k] for k in fields} for r in saved}
    for a, b in combinations(sorted(packs), 2):
        if frozenset((a, b)) in pairs:
            continue
        rel = inferred_pair(a, b, packs[a], packs[b])
        if rel:
            key = edge_key(rel['from'], rel['to'], rel['kind'])
            if key not in suppressed:
                result[key] = rel
    return list(result.values())
