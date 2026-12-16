#!/usr/bin/env python3
"""Scan registered SBB branches and create candidate inventory and prefilled issue links."""
import csv,json,os,re,subprocess,tempfile,urllib.parse
from pathlib import Path

def git(*args,check=True):
 p=subprocess.run(['git',*args],text=True,capture_output=True,timeout=240)
 if check and p.returncode:raise RuntimeError(p.stderr.strip() or 'git failed')
 return p.stdout.strip()
def issue_link(repo,name,url,branch,sha,subject):
 # GitHub's new-issue body query is prefilled Markdown; issue forms cannot have dynamic input defaults.
 body=f'### SBB Repo Name\n{name}\n\n### GitHub Repository URL\n{url}\n\n### Release Branch\n{branch}\n\n### Commit SHA\n{sha}\n\n### Update Description\n{subject}\n'
 query=urllib.parse.urlencode({'title':f'[SBB Update]: {name}','body':body})
 return f'https://github.com/{repo}/issues/new?{query}'
def main():
 repo=os.environ['GITHUB_REPOSITORY'];out=Path(os.environ['CANDIDATE_DIR']);out.mkdir(parents=True,exist_ok=True)
 cfg=git('config','-f','.gitmodules','--get-regexp',r'^submodule\..*\.path$')
 rows=[];errors=[];unchanged=0
 for line in cfg.splitlines():
  key,path=line.split(maxsplit=1);key=key[:-5]
  if not path.startswith('software-building-blocks/'):continue
  name=path.split('/')[-1]
  if os.environ.get('SBB_FILTER') and name!=os.environ['SBB_FILTER']:continue
  try:
   url=git('config','-f','.gitmodules','--get',key+'.url').rstrip('/').removesuffix('.git')
   branch=git('config','-f','.gitmodules','--get',key+'.branch',check=False) or 'main'
   if not re.fullmatch(r'https://github\.com/renesas/[A-Za-z0-9._-]+',url,re.I):raise ValueError('Unsupported repository URL')
   if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]*',branch) or '..' in branch:raise ValueError('Invalid branch')
   old=git('rev-parse','HEAD:'+path)
   tipline=git('ls-remote',url+'.git','refs/heads/'+branch).split()
   if not tipline:raise ValueError('Release branch unavailable')
   tip=tipline[0]
   if old==tip:unchanged+=1;continue
   with tempfile.TemporaryDirectory() as td:
    git('init','-q',td)
    git('-C',td,'fetch','-q','--no-tags',url+'.git','refs/heads/'+branch)
    git('-C',td,'fetch','-q','--no-tags',url+'.git',old)
    if subprocess.run(['git','-C',td,'merge-base','--is-ancestor',old,tip]).returncode:
     raise ValueError('Pinned commit not ancestor of upstream tip; manual review')
    commits=git('-C',td,'log','--reverse','--format=%H%x09%aI%x09%s',old+'..'+tip)
    for commit in commits.splitlines():
     sha,date,subject=commit.split('\t',2)
     rows.append(dict(sbb=name,path=path,repository_url=url,branch=branch,pinned_sha=old,candidate_sha=sha,date=date,subject=subject,status='Available',request_url=issue_link(repo,name,url,branch,sha,subject)))
  except (RuntimeError,ValueError,subprocess.TimeoutExpired) as e:errors.append(f'{path}: {e}')
 # Display status from open issues/PRs using optional JSON exported by workflow.
 requests=json.loads(Path(os.environ['REQUESTS_JSON']).read_text()) if os.environ.get('REQUESTS_JSON') and Path(os.environ['REQUESTS_JSON']).exists() else []
 # A merged request is historical: do not show it again after a later rollback.
 merged={(r.get('name'),r.get('sha','').lower()) for r in requests if r.get('status')=='Merged'}
 visible=[];removed=0
 for row in rows:
  key=(row['sbb'],row['candidate_sha'].lower())
  if key in merged:
   removed+=1
   continue
  matching=[r for r in requests if r.get('sha','').lower()==key[1] and r.get('name')==key[0]]
  if matching:
   r=matching[-1];row['status']=r['status'];row['request_url']=r['url']
  visible.append(row)
 rows=visible
 (out/'candidates.json').write_text(json.dumps({'candidates':rows,'errors':errors,'unchanged':unchanged},indent=2)+'\n')
 with (out/'candidates.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=['sbb','path','repository_url','branch','pinned_sha','candidate_sha','date','subject','status','request_url']);w.writeheader();w.writerows(rows)
 lines=['# SBB Candidate Updates Dashboard','','Discovery does not approve releases. Contributors select the exact SHA; maintainers manually merge validated PRs.','',f'Candidates: {len(rows)} | Previously merged excluded: {removed} | Unchanged SBBs: {unchanged} | Scan warnings: {len(errors)}','','| SBB | Xplore SHA | Candidate SHA | Commit | Status | Request |','|---|---|---|---|---|---|']
 # GitHub Issues requires the header and separator to have the same six columns.
 assert lines[-2].count('|') == lines[-1].count('|') == 7
 for row in rows[:150]:
  subject=row['subject'].replace('|','/').replace('\n',' ')[:70]
  commiturl=f"{row['repository_url']}/commit/{row['candidate_sha']}"
  lines.append(f"| {row['sbb']} | `{row['pinned_sha'][:12]}` | [`{row['candidate_sha'][:12]}`]({commiturl}) | {subject} | {row['status']} | [Request / View]({row['request_url']}) |")
 if len(rows)>150:lines.append(f'\nShowing first 150 of {len(rows)}. Download full CSV from the Actions artifact.')
 if errors:lines+=['','## Warnings']+[f'- {e}' for e in errors[:50]]
 (out/'dashboard.md').write_text('\n'.join(lines)+'\n')
 print(f'[PASS] {len(rows)} candidates, {removed} merged excluded, {len(errors)} warnings')
if __name__=='__main__':main()
