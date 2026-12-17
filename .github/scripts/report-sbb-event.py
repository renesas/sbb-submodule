#!/usr/bin/env python3
"""Create one safe lifecycle event from GitHub event/needs contexts."""
import os,json,re,datetime,pathlib
context=json.loads(os.getenv('EVENT_JSON') or '{}')
needs=json.loads(os.getenv('NEEDS_JSON') or '{}')
issue=context.get('issue') or {}
pr=context.get('pull_request') or {}
text='\n'.join(str(v or '') for v in [issue.get('body'),pr.get('body')])
sha_pattern=r'(?<![a-fA-F0-9])[a-fA-F0-9]{40}(?![a-fA-F0-9])'
# Prefer explicitly labeled SHA over arbitrary references.
sha_match=re.search(r'(?im)^\s*(?:[-*]\s*)?(?:requested|submitted|target|commit)\s*(?:sha|commit)?\s*:\s*`?('+sha_pattern+r')',text)
sha=sha_match.group(1).lower() if sha_match else None
path_match=re.search(r'(?im)^\s*(?:[-*]\s*)?(?:target|sbb\s*path|submodule\s*path)\s*:\s*`?(software-building-blocks/[\w.-]+)',text)
path=path_match.group(1) if path_match else None
repo_match=re.search(r'https://github\.com/([\w.-]+/[\w.-]+)',text)
source_repo=repo_match.group(1) if repo_match else None
outcomes={k:v.get('result','unknown') for k,v in needs.items()}
values=list(outcomes.values())
status='failed' if any(x in ('failure','cancelled','timed_out') for x in values) else ('passed' if 'success' in values else 'skipped')
run=os.getenv('GITHUB_RUN_ID','0');attempt=os.getenv('GITHUB_RUN_ATTEMPT','1');repo=os.getenv('GITHUB_REPOSITORY','')
obj={'schema_version':2,'event_id':f'{repo}:{run}:{attempt}:summary','repository':repo,'source_repository':source_repo,'stage':os.getenv('REPORT_STAGE','unknown'),'status':status,'timestamp':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sbb_path':path,'sbb':path.split('/')[-1] if path else None,'commit_sha':sha,'xplore_sha':os.getenv('GITHUB_SHA'),'issue_number':issue.get('number') or context.get('issue_number'),'pr_number':pr.get('number'),'workflow_run_id':int(run),'workflow_run_attempt':int(attempt),'workflow_url':f"{os.getenv('GITHUB_SERVER_URL','https://github.com')}/{repo}/actions/runs/{run}",'job_results':outcomes,'environment':None,'correlation_id':f'{repo}:issue:{issue["number"]}' if issue.get('number') else (f'{repo}:pr:{pr["number"]}' if pr.get('number') else None)}
pathlib.Path('lifecycle-event.json').write_text(json.dumps(obj,indent=2)+'\n')
print(f'[REPORT] stage={obj["stage"]} status={status} sbb={obj["sbb"]} sha={sha or "unknown"}')
