#!/usr/bin/env python3
"""Write a lifecycle event from GitHub Actions contexts; no invented SHAs."""
import datetime,json,os,pathlib,re

def payload(name):
 try:return json.loads(os.getenv(name) or '{}')
 except ValueError:return {}
event=payload('EVENT_JSON'); needs=payload('NEEDS_JSON'); issue=event.get('issue') or {}; pr=event.get('pull_request') or {}
body='\n'.join(str(x or '') for x in (issue.get('body'),pr.get('body')))

def field(labels):
 for label in labels:
  # GitHub issue forms use Markdown headings followed by the value.
  match=re.search(r'(?im)^\s*(?:#{2,5}\s*|[-*]\s*)?'+label+r'\s*:?\s*(?:\n\s*)?([^\n]+)',body)
  if match:
   value=match.group(1).strip().strip('`').strip()
   if value and not value.startswith('###'):return value
 return None
sha_raw=field([r'Requested\s+(?:Commit\s+)?SHA',r'Target\s+(?:Commit\s+)?SHA',r'Commit\s+SHA'])
sha_match=re.search(r'\b[a-fA-F0-9]{40}\b',sha_raw or '')
sha=sha_match.group(0).lower() if sha_match else None
path_raw=field([r'Target',r'SBB\s+Path',r'Submodule\s+Path'])
path_match=re.search(r'software-building-blocks/[A-Za-z0-9_.-]+',path_raw or '')
path=path_match.group(0) if path_match else None
source=field([r'GitHub\s+Repository\s+URL',r'SBB\s+Repository\s+URL',r'SBB\s+Repo\s+Name'])
repo_match=re.search(r'(?:https://github\.com/)?(renesas/[A-Za-z0-9_.-]+)',source or '')
source_repo=repo_match.group(1) if repo_match else None
if not path and source_repo:path='software-building-blocks/'+source_repo.split('/')[-1]
name=os.getenv('REPORT_STAGE') or os.getenv('GITHUB_WORKFLOW') or 'unknown'
known=['create-requested-sbb-update-pr','validate-sbb-submission','process-sbb-submission','process-sbb-update','validate-xplore-submodules','add-project-card','request-upload-projects']
normalized=re.sub(r'[^a-z0-9]+','-',name.lower()).strip('-')
for stage in known:
 if stage in normalized or stage.replace('-',' ') in name.lower():normalized=stage;break
if normalized=='create-requested-sbb-update-pr':normalized='process-sbb-update'
outcomes={k:v.get('result','unknown') for k,v in needs.items()}
values=list(outcomes.values())
status='failed' if any(x in ('failure','cancelled','timed_out') for x in values) else ('passed' if 'success' in values else 'skipped')
repo=os.getenv('GITHUB_REPOSITORY','');run=os.getenv('GITHUB_RUN_ID','0');attempt=os.getenv('GITHUB_RUN_ATTEMPT','1')
issue_no=issue.get('number') or event.get('issue_number') or os.getenv('INPUT_ISSUE_NUMBER') or None
pr_no=pr.get('number') or None
obj={'schema_version':3,'event_id':f'{repo}:{run}:{attempt}:summary','stage':normalized,'status':status,'repository':repo,'source_repository':source_repo,'sbb_path':path,'sbb':path.rsplit('/',1)[-1] if path else None,'commit_sha':sha,'xplore_sha':os.getenv('GITHUB_SHA'),'issue_number':int(issue_no) if str(issue_no or '').isdigit() else None,'pr_number':pr_no,'timestamp':datetime.datetime.now(datetime.timezone.utc).isoformat(),'workflow_run_id':int(run),'workflow_run_attempt':int(attempt),'workflow_url':f'https://github.com/{repo}/actions/runs/{run}','job_results':outcomes,'environment':os.getenv('R365_ENVIRONMENT') or None}
pathlib.Path('lifecycle-event.json').write_text(json.dumps(obj,indent=2)+'\n')
print(f'[REPORT] {normalized}: {status}; sbb={obj["sbb"] or "unresolved"}; SHA={sha or "unresolved"}')
