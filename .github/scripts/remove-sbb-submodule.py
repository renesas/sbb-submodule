#!/usr/bin/env python3
"""Safely remove one registered SBB gitlink and its .gitmodules entry.

Only changes the parent repository index; never deletes the upstream SBB repo.
Run at repository root with --path <name>, e.g. --path smooth-lighting.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path


def git(*args, check=True):
    p = subprocess.run(['git', *args], text=True, capture_output=True)
    if check and p.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout.strip() if p.returncode == 0 else ''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--path', required=True, help='Submodule name only, e.g. smooth-lighting')
    parser.add_argument('--apply', action='store_true', help='Stage removal; default is preview only')
    args = parser.parse_args()
    name = args.path.strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', name) or '..' in name:
        parser.error('Enter only the submodule name, e.g. smooth-lighting')
    path = f'software-building-blocks/{name}'
    if not Path('.gitmodules').is_file():
        parser.error('.gitmodules not found; run from parent repository root')
    if git('status', '--porcelain'):
        parser.error('Working tree must be clean')

    entries = git('config', '-f', '.gitmodules', '--get-regexp', r'^submodule\..*\.path$', check=False)
    matches = [line.split(None, 1)[0][:-5] for line in entries.splitlines()
               if len(line.split(None, 1)) == 2 and line.split(None, 1)[1] == path]
    if len(matches) != 1:
        parser.error(f'Expected exactly one .gitmodules entry for {path}; found {len(matches)}')
    tree = git('ls-files', '--stage', '--', path).splitlines()
    if len(tree) != 1 or not tree[0].startswith('160000 '):
        parser.error(f'{path} is not a tracked git submodule (mode 160000)')
    print(f'Submodule: {path}\nConfig section: {matches[0]}')
    if not args.apply:
        print('DRY RUN: no changes made. Pass --apply to stage removal.')
        return
    git('config', '-f', '.gitmodules', '--remove-section', matches[0])
    git('add', '--', '.gitmodules')
    git('rm', '--cached', '-f', '--', path)
    print('Staged .gitmodules edit and gitlink deletion; upstream repository is untouched.')


if __name__ == '__main__':
    try:
        main()
    except RuntimeError as exc:
        print(f'::error::{exc}', file=sys.stderr)
        sys.exit(1)
