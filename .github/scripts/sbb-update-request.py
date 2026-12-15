#!/usr/bin/env python3
"""Validate an issue's exact requested SHA against the parent gitlink."""
import argparse,json,re,subprocess,tempfile
from pathlib import Path

def git(*args,check=True):
 p=subprocess.run(['git',*args],capture_output=True,text=True,timeout=180)
 if check and p.returncode: raise ValueError(p.stderr.strip() or 'git failed')
 return p.stdout.strip()
def fields(body):
 parts=re.split(r'(?m)^###\s+(.+?)\s*$',body.replace('\r\n','\n'))
 return {parts[i].strip():parts[i+1].strip() for i in range(1,len(parts)-1,2)}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--issue',required=True);ap.add_argument('--output',required=True);a=ap.parse_args()
 issue=json.loads(Path(a.issue).read_text());f=fields(issue.get('body') or '')
 def req(k):
  v=f.get(k,'').strip()
  if not v or v=='_No response_':raise ValueError('Missing '+k)
  return v
 name=req('SBB Repo Name');branch=req('Release Branch');sha=req('Commit SHA').lower();url=req('GitHub Repository URL').rstrip('/').removesuffix('.git')
 if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}',name) or '..' in name:raise ValueError('Invalid name')
 if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,127}',branch) or '..' in branch or '//' in branch or branch.endswith(('/', '.lock')):raise ValueError('Invalid branch')
 if not re.fullmatch(r'[0-9a-f]{40}',sha):raise ValueError('Commit SHA must be 40 hex characters')
 if url.lower()!=f'https://github.com/renesas/{name}'.lower():raise ValueError('Repository URL mismatch')
 path='software-building-blocks/'+name
 entries=git('config','-f','.gitmodules','--get-regexp',r'^submodule\..*\.path$')
 keys=[p[0][:-5] for line in entries.splitlines() if len(p:=line.split(maxsplit=1))==2 and p[1]==path]
 if len(keys)!=1:raise ValueError('SBB is not registered in Xplore')
 if git('config','-f','.gitmodules','--get',keys[0]+'.url').rstrip('/').removesuffix('.git').lower()!=url.lower():raise ValueError('Registered URL mismatch')
 registered=git('config','-f','.gitmodules','--get',keys[0]+'.branch',check=False)
 if registered and registered!=branch:raise ValueError('Release branch mismatch')
 old=git('rev-parse','HEAD:'+path)
 if old==sha:raise ValueError('SHA already pinned')
 with tempfile.TemporaryDirectory() as td:
  git('init','-q',td)
  git('-C',td,'fetch','-q','--no-tags',url+'.git','refs/heads/'+branch)
  git('-C',td,'cat-file','-e',sha+'^{commit}')
  if subprocess.run(['git','-C',td,'merge-base','--is-ancestor',sha,'FETCH_HEAD']).returncode:raise ValueError('Requested SHA not reachable from release branch')
  git('-C',td,'fetch','-q','--no-tags',url+'.git',old)
  forward=subprocess.run(['git','-C',td,'merge-base','--is-ancestor',old,sha]).returncode==0
  backward=subprocess.run(['git','-C',td,'merge-base','--is-ancestor',sha,old]).returncode==0
 direction='forward' if forward else 'rollback' if backward else 'diverged'
 if direction=='diverged':raise ValueError('Diverged history needs exceptional manual review')
 result=dict(name=name,path=path,url=url,branch=branch,sha=sha,old=old,direction=direction,description=req('Update Description'))
 Path(a.output).write_text(json.dumps(result,indent=2)+'\n')
 print(f'[PASS] {path}: {old} -> {sha} ({direction})')
if __name__=='__main__':
 try:main()
 except (ValueError,OSError,subprocess.TimeoutExpired) as e:print('::error::'+str(e));raise SystemExit(1)
