#!/usr/bin/env python3
"""Validate an Xplore SBB issue and emit canonical metadata as JSON.
No untrusted shell interpolation; no changes to the repository.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z')
BRANCH = re.compile(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,127}\Z')
BOARDS = {'FPB-RA0L1', 'FPB-RA2E3', 'FPB-RA4E2', 'FPB-RA6E2', 'FPB-RA8E1'}


def parse(body):
    parts = re.split(r'(?m)^###[ \t]+(.+?)[ \t]*$', body.replace('\r\n', '\n'))
    return {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts)-1, 2)}


def validate(issue, remote=True):
    f = parse(issue.get('body') or '')
    def required(key):
        value = f.get(key, '').strip()
        if not value or value == '_No response_':
            raise ValueError(f'Missing field: {key}')
        return value

    name = required('SBB Repo Name')
    if not NAME.fullmatch(name) or '..' in name or name.endswith('.git'):
        raise ValueError('Invalid SBB Repo Name')
    url = required('GitHub Repository URL')
    u = urlsplit(url)
    if (u.scheme != 'https' or u.netloc.lower() != 'github.com' or u.query or u.fragment or
            u.username or u.password or u.port):
        raise ValueError('Repository must be https://github.com/renesas/<name>')
    repo_path = u.path.strip('/').removesuffix('.git')
    if repo_path.lower() != f'renesas/{name}'.lower():
        raise ValueError('Repository URL must match SBB Repo Name in renesas organization')
    branch = required('Release Branch')
    if (not BRANCH.fullmatch(branch) or '..' in branch or '//' in branch or
            branch.endswith(('/', '.lock')) or '@{' in branch):
        raise ValueError('Invalid Release Branch')
    sha = required('Commit SHA').lower()
    if not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError('Commit SHA must be exactly 40 hex characters')
    doc = required('GitHub.io Document URL')
    d = urlsplit(doc)
    if (d.scheme != 'https' or d.netloc.lower() != 'renesas.github.io' or
            d.path.strip('/').lower() != name.lower() or d.query or d.fragment):
        raise ValueError('Documentation URL must be https://renesas.github.io/<SBB Repo Name>/')
    marketing = required('SBB Marketing Name')
    if len(marketing) > 120 or '\n' in marketing:
        raise ValueError('Marketing name must be one line, at most 120 characters')
    description = required('SBB Description')
    project_type = required('Project Source Type')
    if project_type not in ('CMAKE', 'RASC_CMAKE', 'Other'):
        raise ValueError('Invalid Project Source Type')
    selected = re.findall(r'(?mi)^\s*-\s*\[x\]\s*(FPB-[A-Za-z0-9]+)\s*$', f.get('Supported Boards', ''))
    if not selected or any(b.upper() not in BOARDS for b in selected):
        raise ValueError('Select at least one supported board')
    path = f'software-building-blocks/{name}'
    # Compatibility with old issue forms; new form does not ask for this field.
    supplied = f.get('Xplore Submodule Directory', '').strip()
    if supplied and supplied != path:
        raise ValueError(f'Xplore Submodule Directory must equal {path}')
    if remote:
        result = subprocess.run(['git', '-c', 'protocol.file.allow=never', 'ls-remote', '--exit-code',
                                 '--heads', f'https://github.com/renesas/{name}.git', f'refs/heads/{branch}'],
                                text=True, capture_output=True, timeout=75)
        if result.returncode or not result.stdout.strip():
            raise ValueError(f'Release branch {branch} is not publicly reachable')
    if remote:
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(['git','init','-q',td],check=True,timeout=20)
            fetched=subprocess.run(['git','-C',td,'-c','protocol.file.allow=never','fetch','-q','--no-tags',f'https://github.com/renesas/{name}.git',f'refs/heads/{branch}'],capture_output=True,text=True,timeout=120)
            if fetched.returncode: raise ValueError('Cannot fetch release branch: '+fetched.stderr[-300:])
            exists=subprocess.run(['git','-C',td,'cat-file','-e',f'{sha}^{{commit}}'],capture_output=True)
            ancestor=subprocess.run(['git','-C',td,'merge-base','--is-ancestor',sha,'FETCH_HEAD']) if exists.returncode == 0 else None
            if ancestor is None or ancestor.returncode: raise ValueError('SHA is not reachable from release branch')
    return {'sha': sha, 'name': name, 'url': f'https://github.com/renesas/{name}.git',
            'branch': branch, 'directory': path, 'marketing_name': marketing,
            'document_url': f'https://renesas.github.io/{name}/',
            'description': description, 'project_type': project_type,
            'boards': list(dict.fromkeys(b.upper() for b in selected))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--issue-json', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--skip-remote', action='store_true')
    args = ap.parse_args()
    issue = json.loads(args.issue_json.read_text())
    details = validate(issue, not args.skip_remote)
    args.output.write_text(json.dumps(details, indent=2) + '\n')
    print(f"[PASS] {details['directory']}: submission fields and release branch validated")


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        print(f'::error::{exc}', file=sys.stderr)
        sys.exit(1)
