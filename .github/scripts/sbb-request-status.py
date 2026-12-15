#!/usr/bin/env python3
"""Fetch open/closed SBB update issues and PRs for dashboard status."""
import json,os,re,subprocess
from pathlib import Path
repo=os.environ['GITHUB_REPOSITORY']
def gh(*args):
 p=subprocess.run(['gh',*args],capture_output=True,text=True,timeout=120,check=True)
 return json.loads(p.stdout)
issues=sum(gh('api','--paginate','--slurp',f'repos/{repo}/issues?state=all&per_page=100'),[])
prs=sum(gh('api','--paginate','--slurp',f'repos/{repo}/pulls?state=all&per_page=100'),[])
records=[]
for issue in issues:
 if 'pull_request' in issue or not issue.get('title','').startswith('[SBB Update]:'):continue
 body=issue.get('body') or ''
 fields=re.split(r'(?m)^###\s+(.+?)\s*$',body)
 f={fields[i].strip():fields[i+1].strip() for i in range(1,len(fields)-1,2)}
 sha=f.get('Commit SHA','').strip().lower();name=f.get('SBB Repo Name','').strip()
 if not re.fullmatch('[0-9a-f]{40}',sha) or not name:continue
 linked=[p for p in prs if f'issue #{issue["number"]}' in (p.get('title') or '').lower() or f'Closes #{issue["number"]}' in (p.get('body') or '')]
 status='Merged' if any(p.get('merged_at') for p in linked) else 'PR Open' if any(p['state']=='open' for p in linked) else 'Requested' if issue['state']=='open' else 'Closed'
 records.append(dict(name=name,sha=sha,status=status,url=linked[-1]['html_url'] if linked else issue['html_url']))
Path(os.environ['REQUESTS_JSON']).write_text(json.dumps(records)+'\n')
