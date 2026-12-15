#!/usr/bin/env python3
"""Validate an exact contributor-selected SBB SHA, including intentional rollback."""
import argparse, json, re, subprocess, tempfile
from pathlib import Path

def git(*args, check=True):
    p = subprocess.run(['git', *args], text=True, capture_output=True, timeout=180)
    if check and p.returncode:
        raise ValueError(p.stderr.strip() or 'Git command failed')
    return p.stdout.strip()

def fields(body):
    parts = re.split(r'(?m)^###\s+(.+?)\s*$', body.replace('\r\n', '\n'))
    return {parts[i].strip(): parts[i+1].strip() for i in range(1, len(parts)-1, 2)}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--issue', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    issue = json.loads(Path(args.issue).read_text())
    f = fields(issue.get('body') or '')
    def required(k):
        value = f.get(k, '').strip()
        if not value or value == '_No response_':
            raise ValueError(f'Missing {k}')
        return value
    name = required('SBB Repo Name')
    branch = required('Release Branch')
    sha = required('Commit SHA').lower()
    url = required('GitHub Repository URL').rstrip('/').removesuffix('.git')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}', name) or '..' in name:
        raise ValueError('Invalid SBB name')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,127}', branch) or '..' in branch or '//' in branch or branch.endswith(('/', '.lock')):
        raise ValueError('Invalid release branch')
    if not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError('Commit SHA must be 40 hex characters')
    if url.lower() != f'https://github.com/renesas/{name}'.lower():
        raise ValueError('Repository URL does not match Renesas SBB name')
    path = f'software-building-blocks/{name}'
    config = git('config', '-f', '.gitmodules', '--get-regexp', r'^submodule\..*\.path$')
    keys = [parts[0][:-5] for line in config.splitlines() if len(parts := line.split(maxsplit=1)) == 2 and parts[1] == path]
    if len(keys) != 1:
        raise ValueError('SBB not registered in parent repository')
    if git('config', '-f', '.gitmodules', '--get', keys[0]+'.url').rstrip('/').removesuffix('.git').lower() != url.lower():
        raise ValueError('Registered SBB URL mismatch')
    if git('config', '-f', '.gitmodules', '--get', keys[0]+'.branch', check=False) != branch:
        raise ValueError('Registered release branch mismatch')
    old = git('rev-parse', 'HEAD:'+path)
    if old == sha:
        raise ValueError('Requested SHA already pinned in Xplore')
    with tempfile.TemporaryDirectory() as td:
        git('init', '-q', td)
        git('-C', td, 'fetch', '-q', '--no-tags', url+'.git', 'refs/heads/'+branch)
        git('-C', td, 'cat-file', '-e', sha+'^{commit}')
        if subprocess.run(['git', '-C', td, 'merge-base', '--is-ancestor', sha, 'FETCH_HEAD']).returncode:
            raise ValueError('Requested SHA is not reachable from release branch')
        git('-C', td, 'fetch', '-q', '--no-tags', url+'.git', old)
        forward = subprocess.run(['git', '-C', td, 'merge-base', '--is-ancestor', old, sha]).returncode == 0
        rollback = subprocess.run(['git', '-C', td, 'merge-base', '--is-ancestor', sha, old]).returncode == 0
    direction = 'forward' if forward else 'rollback' if rollback else 'diverged'
    # Diverged history is not a normal older release; require a separate manual process.
    if direction == 'diverged':
        raise ValueError('Requested SHA is on a divergent history; requires exceptional manual review')
    result = {'name': name, 'path': path, 'url': url, 'branch': branch, 'sha': sha,
              'old': old, 'direction': direction, 'description': required('Update Description')}
    Path(args.output).write_text(json.dumps(result, indent=2)+'\n')
    print(f'[PASS] {path}: {old} -> {sha} ({direction})')
    if direction == 'rollback':
        print('::warning::ROLLBACK requested: maintainer must review regression, R365 publishing impact, and approve manually')

if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        print(f'::error::{exc}')
        raise SystemExit(1)
