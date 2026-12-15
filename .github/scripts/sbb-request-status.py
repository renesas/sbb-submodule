#!/usr/bin/env python3
"""Resolve SBB update requests and merged PRs for candidate dashboard cleanup."""
import json
import os
import re
import subprocess
from pathlib import Path

repo = os.environ['GITHUB_REPOSITORY']

def gh(*args):
    p = subprocess.run(['gh', *args], capture_output=True, text=True, timeout=180, check=True)
    return json.loads(p.stdout)

def paged(endpoint):
    return sum(gh('api', '--paginate', '--slurp', endpoint), [])

issues = paged(f'repos/{repo}/issues?state=all&per_page=100')
prs = paged(f'repos/{repo}/pulls?state=all&per_page=100')
records = []
for issue in issues:
    if 'pull_request' in issue or not issue.get('title', '').startswith('[SBB Update]:'):
        continue
    parts = re.split(r'(?m)^###\s+(.+?)\s*$', issue.get('body') or '')
    fields = {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    sha = fields.get('Commit SHA', '').strip().lower()
    name = fields.get('SBB Repo Name', '').strip()
    if not re.fullmatch(r'[0-9a-f]{40}', sha) or not name:
        continue
    number = issue['number']
    linked = []
    for pr in prs:
        body = pr.get('body') or ''
        # Only PRs created by the request workflow, with the exact requested SHA.
        issue_match = re.search(rf'(?im)^\s*Closes\s+#{number}\s*$', body)
        sha_match = re.search(r'(?im)^\s*-\s*Requested SHA:\s*`([0-9a-f]{40})`\s*$', body)
        target_match = re.search(r'(?im)^\s*-\s*Target:\s*`software-building-blocks/([^`]+)`\s*$', body)
        if issue_match and sha_match and target_match and sha_match.group(1).lower() == sha and target_match.group(1) == name:
            linked.append(pr)
    merged = [p for p in linked if p.get('merged_at') and p.get('base', {}).get('ref') == 'main']
    opened = [p for p in linked if p.get('state') == 'open']
    selected = (merged or opened or linked or [None])[-1]
    status = 'Merged' if merged else 'PR Open' if opened else 'Requested' if issue['state'] == 'open' else 'Closed'
    records.append({'name': name, 'sha': sha, 'status': status,
                    'url': selected['html_url'] if selected else issue['html_url']})
Path(os.environ['REQUESTS_JSON']).write_text(json.dumps(records, indent=2) + '\n')
print(f'[PASS] Resolved {len(records)} SBB update requests; {sum(r["status"] == "Merged" for r in records)} merged')
