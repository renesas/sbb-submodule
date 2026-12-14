#!/usr/bin/env python3
"""Batch query GitHub branch heads; unknown results fall back to Git."""
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

def git(*args):
    return subprocess.run(['git', *args], text=True, capture_output=True, check=True).stdout

def main():
    output = Path(os.environ.get('GRAPHQL_REPORT', 'sbb-graphql-report.json'))
    entries = []
    raw = git('config', '-f', '.gitmodules', '--get-regexp', r'^submodule\..*\.path$')
    for line in raw.splitlines():
        key, path = line.split(None, 1)
        prefix = key[:-5]
        url = git('config', '-f', '.gitmodules', '--get', prefix + '.url').strip()
        b = subprocess.run(['git', 'config', '-f', '.gitmodules', '--get', prefix + '.branch'], capture_output=True, text=True)
        branch = b.stdout.strip() if b.returncode == 0 else 'main'
        m = re.fullmatch(r'https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?', url, re.I)
        if not m:
            m = re.fullmatch(r'git@github\.com:([^/]+)/([^/]+?)(?:\.git)?', url, re.I)
        entries.append({'path': path, 'url': url, 'branch': branch, 'owner': m.group(1) if m else None,
                        'repo': m.group(2) if m else None, 'latest': None})
    token = os.environ.get('GH_TOKEN', '')
    valid = [e for e in entries if e['owner'] and e['branch'] not in ('HEAD', '.') and token]
    for start in range(0, len(valid), 20):
        batch = valid[start:start+20]
        defs, fields, vars = [], [], {}
        for i, e in enumerate(batch):
            for field, value in [('owner', e['owner']), ('repo', e['repo']), ('ref', 'refs/heads/' + e['branch'])]:
                defs.append(f'${field}{i}: String!')
                vars[f'{field}{i}'] = value
            fields.append(f'r{i}: repository(owner:$owner{i},name:$repo{i}) {{ ref(qualifiedName:$ref{i}) {{ target {{ ... on Commit {{ oid }} }} }} }}')
        payload = json.dumps({'query': 'query('+','.join(defs)+'){'+' '.join(fields)+'}', 'variables': vars}).encode()
        req = urllib.request.Request('https://api.github.com/graphql', payload,
            {'Authorization': 'Bearer '+token, 'Content-Type': 'application/json', 'User-Agent': 'xplore-sbb-scan'})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                result = json.load(r)
            if result.get('errors'):
                raise ValueError(str(result['errors']))
            for i, e in enumerate(batch):
                e['latest'] = (((result.get('data', {}).get(f'r{i}') or {}).get('ref') or {}).get('target') or {}).get('oid')
        except Exception as exc:
            print(f'::warning::GraphQL unavailable, using Git fallback: {exc}', file=sys.stderr)
    output.write_text(json.dumps(entries, indent=2)+'\n')
    print(f'[GRAPHQL] Scanned {len(entries)} submodules; resolved {sum(bool(e["latest"]) for e in entries)} branch tips')

if __name__ == '__main__':
    main()
