"""Refresh only the public docs from production; SDK generation snapshots stay unchanged."""
import json
import sys
from pathlib import Path
from urllib.request import urlopen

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


def merge(spec, overlay):
    """Add the overlay to the spec: objects merge, and each other value replaces the old one."""
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(spec.get(key), dict):
            merge(spec[key], value)
        else:
            spec[key] = value


def load_local():
    """Rename the specs already in docs/openapi, for example after `task docs:sync`."""
    return {v: public_info(json.loads((ROOT / f'docs/openapi/v{v}.json').read_text()), v) for v in (2, 3, 4)}


def refresh(local=False):
    specs = load_local() if local else {}
    for version in () if local else (2, 3, 4):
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
    merge(specs[4], overlay)
    # Fetch and parse every version successfully before replacing any local file.
    for version, spec in specs.items():
        for directory, indent in [('docs/openapi', 2), ('docs/cloud/openapi', 4)]:
            (ROOT / directory / f'v{version}.json').write_text(
                json.dumps(spec, indent=indent, ensure_ascii=True) + '\n'
            )
        print(f'V{version}: {len(spec["paths"])} paths from {"docs" if local else "production"}')


if __name__ == '__main__':
    refresh(local='--local' in sys.argv)
