#!/usr/bin/env python3
"""Emit one evidence-grounded event per changed SBB gitlink in a parent commit range."""
import argparse,datetime,json,os,pathlib,re,subprocess
p=argparse.ArgumentParser()
p.add_argument('--before',default='');p.add_argument('--after',required=True)
p.add_argument('--stage',required=True,choices=['add-project-card','request-upload-projects'])
p.add_argument('--job-result',default='unknown');p.add_argument('--environment',default='')
p.add_argument('--output',required=True);a=p.parse_args()
out=pathlib.Path(a.output);out.mkdir(parents=True,exist_ok=True)
sha_re=re.compile(r'^[0-9a-fA-F]{40}$')
def git(*args):return subprocess.check_output(['git',*args],stderr=subprocess.PIPE).decode().strip()
def tree(ref):
 result={}
 for line in subprocess.check_output(['git','ls-tree','-r','-z',ref]).split(b'\0'):
  if not line:continue
  header,rawpath=line.split(b'\t',1)
  mode,typ,sha=header.decode().split()
  path=rawpath.decode('utf-8','surrogateescape')
  if mode=='160000' and re.fullmatch(r'software-building-blocks/[A-Za-z0-9_.-]+',path):result[path]=sha
 return result
before=a.before
if not before:
 try:before=git('rev-parse',a.after+'^')
 except subprocess.CalledProcessError:before=''
if before and (not sha_re.fullmatch(before) or set(before)=={'0'}):before=''
if not sha_re.fullmatch(a.after):raise SystemExit('Invalid after SHA')
old=tree(before) if before else {};new=tree(a.after)
paths=sorted(p for p,sha in new.items() if old.get(p)!=sha and (a.stage!='add-project-card' or p not in old))
status={'success':'passed','failure':'failed','cancelled':'cancelled','skipped':'skipped'}.get(a.job_result,'unknown')
for path in paths:
 sha=new[path];sbb=path.rsplit('/',1)[-1]
 repo=os.getenv('GITHUB_REPOSITORY','');run=os.getenv('GITHUB_RUN_ID','0');attempt=os.getenv('GITHUB_RUN_ATTEMPT','1')
 event={'schema_version':3,'event_id':f'{repo}:{run}:{attempt}:{a.stage}:{sbb}:{sha}','stage':a.stage,'status':status,'status_scope':'workflow_job','repository':repo,'sbb':sbb,'sbb_path':path,'commit_sha':sha,'previous_commit_sha':old.get(path),'xplore_sha':a.after,'before_parent_sha':before or None,'timestamp':datetime.datetime.now(datetime.timezone.utc).isoformat(),'workflow_run_id':int(run),'workflow_run_attempt':int(attempt),'workflow_url':f'https://github.com/{repo}/actions/runs/{run}','environment':a.environment or None,'correlation_id':f'{repo}:sbb:{sbb}:sha:{sha}'}
 (out/(sbb+'-'+sha[:12]+'.json')).write_text(json.dumps(event,indent=2)+'\n',encoding='utf-8')
 print(f'[EVENT] {a.stage} {path} {sha} {status}')
print(f'[SUMMARY] {len(paths)} eligible changed gitlinks; status reflects workflow job, not verified operation outcome')
