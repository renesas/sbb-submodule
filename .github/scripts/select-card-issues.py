#!/usr/bin/env python3
"""Resolve newly added submodules to the issue explicitly linked by a merged PR."""
import argparse
import os
import json
import re
import sys
from pathlib import Path

TARGET = re.compile(r'(?m)^\s*-\s*Target:\s*`(software-building-blocks/[A-Za-z0-9._-]+)`\s*$')
ISSUE = re.compile(r'(?mi)^\s*(?:Refs|Closes|Fixes|Resolves)\s+#([1-9][0-9]*)\s*$')


def select(prs, directories):
    result = []
    for directory in directories:
        matches = []
        for pr in prs:
            if not pr.get('merged_at') or (pr.get('base') or {}).get('ref') != os.environ.get('BASE_BRANCH', 'main'):
                continue
            body = pr.get('body') or ''
            targets = TARGET.findall(body)
            issues = ISSUE.findall(body)
            if directory in targets and len(set(issues)) == 1 and len(targets) == 1:
                matches.append({'dir': directory, 'issue': int(issues[0]), 'pr': pr['number']})
        if len(matches) != 1:
            raise ValueError(f'{directory}: expected one merged PR with a unique linked issue; found {len(matches)}')
        result.append(matches[0])
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prs', required=True, type=Path)
    ap.add_argument('--dirs', required=True, type=Path)
    ap.add_argument('--output', required=True, type=Path)
    a = ap.parse_args()
    selected = select(json.loads(a.prs.read_text()), [x for x in a.dirs.read_text().splitlines() if x])
    a.output.write_text(json.dumps(selected, indent=2) + '\n')
    for item in selected:
        print(f"{item['dir']}: merged PR #{item['pr']} -> submission issue #{item['issue']}")


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        print(f'::error::{exc}', file=sys.stderr)
        sys.exit(1)
