"""Refresh only the public docs from production; SDK generation snapshots stay unchanged.

python3 scripts/refresh_docs_openapi.py          all versions
python3 scripts/refresh_docs_openapi.py --v4     only V4 from production
python3 scripts/refresh_docs_openapi.py --local  the files that are already in docs/openapi
python3 scripts/refresh_docs_openapi.py --check  fail when production V4 differs from the docs in a way this file does not explain
"""
import json
import sys
from pathlib import Path
from urllib.request import urlopen

from build_llms_full import SITE, operations

ROOT = Path(__file__).resolve().parents[1]
LEGACY = {2: ' Legacy, use v4 for new work.', 3: ' Legacy, use v4 for new work.', 4: ''}


def public_info(spec, version):
    """Name every published spec Browser Use Cloud API, keep its version, link docs and pricing."""
    spec['info'] = {
        'title': 'Browser Use Cloud API',
        'summary': 'Stealth browser infrastructure for AI agents',
        'description': (
            'Cloud browsers you connect to over CDP, and agent runs that finish web tasks.'
            f'{LEGACY[version]} Docs: https://docs.browser-use.com. Pricing: https://browser-use.com/pricing.'
        ),
        'version': spec['info']['version'],
    }
    spec['externalDocs'] = {
        'description': f'Browser Use Cloud API v{version} docs',
        'url': 'https://docs.browser-use.com/cloud/api-v4-overview' if version == 4 else 'https://docs.browser-use.com/cloud/api-v2-overview',
    }
    # Keep info and externalDocs at the top, where readers and tools look first.
    return {'openapi': spec.pop('openapi'), 'info': spec.pop('info'), 'externalDocs': spec.pop('externalDocs'), **spec}


def operation_list(spec):
    return [op for path in spec['paths'].values() for op in path.values() if isinstance(op, dict) and 'summary' in op]


def mark_legacy(specs):
    """Open each v2 and v3 page with the word legacy and where to go in v4."""
    current = {route.removesuffix('.md') for _, route in operations(specs[4], 'v4')}
    guides = {2: '/cloud/legacy/migrate-v2-to-v4', 3: '/cloud/api-v4-overview'}
    for version, guide in guides.items():
        for op, (summary, route) in zip(operation_list(specs[version]), operations(specs[version], 'v4'), strict=True):
            call = route.removesuffix('.md')
            start = f'**Legacy V{version} API.** For new code, use [V4]({SITE}{guide}).'
            # A session or task call with the same name does something else in v4, so those link the guide.
            if call in current and call.split('/')[1] in ('browsers', 'profiles', 'workspaces'):
                start = f'**Legacy V{version} API.** For new code, use [{summary} in V4]({SITE}/cloud/api-{call}).'
                if call == 'v4/workspaces/delete-workspace':
                    start += ' It archives the workspace and keeps the files, so delete the files first.'
            elif call.split('/')[1] in ('billing', 'x402'):
                start = f'**Legacy V{version} API.** V4 has no call for this yet, so you can still use this one. For all other new code, use [V4]({SITE}{guide}).'
            text = op.get('description', '')
            if text.startswith('**Legacy V'):
                text = text.partition('\n\n')[2]
            op['description'] = f'{start}\n\n{text}'.rstrip()


def merge(spec, overlay):
    """Add the overlay to the spec: objects merge, and each other value replaces the old one."""
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(spec.get(key), dict):
            merge(spec[key], value)
        else:
            spec[key] = value


# What production says where the overlay replaces a value. A new value there must be read before it is replaced.
REPLACED = {
    ('RunCreateRequest', 'properties', 'secretBindings', 'description'): (
        'Credentials this run may use without ever seeing them. The agent can ask the server to type a '
        'binding by alias on one of its allowed domains; it cannot read the value. Bindings are not '
        'persisted past the run.\n\n'
        'Explicit secretBindings and fields from opVaultId share a limit of 20 bindings per run. Each '
        'credential field counts as one binding. A username, password, and one-time password from one '
        'item count as three bindings. The API rejects requests above this limit with HTTP 422.'
    ),
}


def fail_if_replaced_changed(spec, overlay):
    """Stop when the overlay would hide a change of production."""
    def replaced(old, new, where=()):
        for key, value in new.items():
            if key in old and isinstance(value, dict) and isinstance(old[key], dict):
                yield from replaced(old[key], value, (*where, key))
            elif key in old:
                yield (*where, key), old[key]
    found = dict(replaced(spec['components']['schemas'], overlay['components']['schemas']))
    if found != REPLACED:
        raise ValueError(f'Production changed a value that the overlay replaces: {[" > ".join(k) for k in found.keys() | REPLACED.keys() if found.get(k) != REPLACED.get(k)]}')


def fail_if_public(spec, overlay):
    """Stop when production publishes a private beta part itself, because the beta mark can then be wrong."""
    schemas = spec['components']['schemas']
    public = [path for path in overlay['paths'] if path in spec['paths']]
    for name, schema in overlay['components']['schemas'].items():
        if 'type' in schema:
            public += [name] if name in schemas else []
        else:
            # A property with its own type is new. One with only a description changes a text of production.
            old = schemas[name]['properties']
            public += [f'{name}.{key}' for key, value in schema.get('properties', {}).items() if 'type' in value and key in old]
    if public:
        raise ValueError(f'Production now publishes these private beta parts, check them and the overlay: {public}')


TRACE_HEADERS = {'traceparent', 'tracestate', 'baggage'}
STOPPED_MODEL = 'minimax-m3'
STOPPED_TEXT = 'minimax-m3 is stopped; requests for it are refused. '


def remove_unavailable(spec, strict=True):
    """Leave out what production names but customers cannot use. With strict, a rule fails when it has nothing to remove."""
    # The trace export works only for projects that Browser Use turned it on for.
    for path in ('/runs', '/sessions/{session_id}/queue'):
        call = spec['paths'][path]['post']
        kept = [item for item in call.get('parameters', []) if item['name'] not in TRACE_HEADERS]
        if strict and len(call.get('parameters', [])) - len(kept) != len(TRACE_HEADERS):
            raise ValueError(f'The trace headers of POST {path} changed in production')
        call.pop('parameters', None)
        if kept:
            call['parameters'] = kept
    # An SDK snapshot can still name this call, which production leaves out because it is not open to all projects.
    if not strict:
        spec['paths'].pop('/browsers/{session_id}/files', None)
    model = spec['components']['schemas']['RunCreateRequest']['properties']['model']
    if strict and STOPPED_TEXT not in model['description']:
        raise ValueError(f'{STOPPED_MODEL} changed in production')
    model['description'] = model['description'].replace(STOPPED_TEXT, '')


def remove_stopped_model(node, strict):
    """No API version offers this model. Production must not list it; an older SDK snapshot still can."""
    if isinstance(node, list):
        for item in node:
            remove_stopped_model(item, strict)
    elif isinstance(node, dict):
        if isinstance(node.get('enum'), list) and STOPPED_MODEL in node['enum']:
            if strict:
                raise ValueError(f'Production offers {STOPPED_MODEL} again')
            node['enum'].remove(STOPPED_MODEL)
        for item in node.values():
            remove_stopped_model(item, strict)


def load_local():
    """Rename the specs already in docs/openapi, for example after `task docs:sync`."""
    return {v: public_info(json.loads((ROOT / f'docs/openapi/v{v}.json').read_text()), v) for v in (2, 3, 4)}


def differences(old, new, where=''):
    """The place of each value that is not the same in both files."""
    if isinstance(old, dict) and isinstance(new, dict):
        for key in dict.fromkeys([*old, *new]):
            if key not in old or key not in new:
                yield f'{where} > {key}: only in {"production" if key in new else "the docs"}'
            else:
                yield from differences(old[key], new[key], f'{where} > {key}')
    elif old != new:
        yield f'{where}: changed'


def build(fetch):
    """Each spec as the docs show it: the versions in fetch from production, the others from docs/openapi."""
    specs = load_local()
    for version in fetch:
        url = f'https://api.browser-use.com/api/v{version}/openapi.json'
        with urlopen(url, timeout=30) as response:
            spec = json.load(response)
        if not spec.get('openapi') or not spec.get('paths'):
            raise ValueError(f'Invalid OpenAPI response from {url}')
        specs[version] = public_info(spec, version)
    # Production leaves the routes of a private beta out of its spec, so the docs add them to V4.
    overlay = json.loads((ROOT / 'scripts/docs_openapi_private_beta.json').read_text())
    # An overlay schema without a type extends a schema of production, which must still exist.
    if gone := [name for name, schema in overlay['components']['schemas'].items() if 'type' not in schema and name not in specs[4]['components']['schemas']]:
        raise ValueError(f'The overlay extends schemas that production no longer has: {gone}')
    if 4 in fetch:
        fail_if_public(specs[4], overlay)
        fail_if_replaced_changed(specs[4], overlay)
    # A local file can be raw production text or a file that this script already wrote.
    remove_unavailable(specs[4], strict=4 in fetch)
    for version, spec in specs.items():
        remove_stopped_model(spec, strict=version in fetch)
    merge(specs[4], overlay)
    mark_legacy(specs)
    return specs


def check():
    """Compare production V4 with the docs. Every difference that this file does not make is news."""
    new = build((4,))[4]
    news = {}
    for directory in ('docs/openapi', 'docs/cloud/openapi'):
        for place in differences(json.loads((ROOT / directory / 'v4.json').read_text()), new):
            news.setdefault(place, directory)
    for place, directory in news.items():
        print(f'{directory}/v4.json{place}')
    if news:
        print(f'{len(news)} differences. Run python3 scripts/refresh_docs_openapi.py --v4, then '
              'python3 scripts/build_llms_full.py, and decide on each one before you commit.')
    return 1 if news else 0


def refresh(fetch):
    specs = build(fetch)
    # Fetch and parse every version successfully before replacing any local file.
    for version, spec in specs.items():
        for directory, indent in [('docs/openapi', 2), ('docs/cloud/openapi', 4)]:
            (ROOT / directory / f'v{version}.json').write_text(
                json.dumps(spec, indent=indent, ensure_ascii=True) + '\n'
            )
        print(f'V{version}: {len(spec["paths"])} paths from {"production" if version in fetch else "docs"}')


if __name__ == '__main__':
    if '--check' in sys.argv:
        sys.exit(check())
    refresh(() if '--local' in sys.argv else (4,) if '--v4' in sys.argv else (2, 3, 4))
