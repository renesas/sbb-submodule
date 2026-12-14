#!/usr/bin/env python3
"""Validate contributor-selected update SHA against registered gitlink and release branch."""
import argparse,json,re,subprocess,tempfile
from pathlib import Path
def git(*args,check=True,cwd=None):
    p=subprocess.run(['git',*args],cwd=cwd,text=True,capture_output=True,timeout=180)
    if check and p.returncode: raise ValueError(p.stderr.strip() or 'git command failed')
    return p.stdout.strip()
def fields(body):
    chunks=re.split(r'(?m)^###\s+(.+?)\s*$',body.replace('\r\n','\n'))
    return {chunks[i].strip():chunks[i+1].strip() for i in range(1,len(chunks)-1,2)}
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--issue',required=True);ap.add_argument('--output',required=True);a=ap.parse_args()
    issue=json.loads(Path(a.issue).read_text());f=fields(issue.get('body') or '')
    def req(k):
        v=f.get(k,'').strip()
        if not v or v=='_No response_': raise ValueError('Missing '+k)
        return v
    name=req('SBB Repo Name');branch=req('Release Branch');sha=req('Commit SHA').lower();url=req('GitHub Repository URL').rstrip('/').removesuffix('.git')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}',name) or '..' in name: raise ValueError('Invalid SBB name')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,127}',branch) or '..' in branch or '//' in branch or branch.endswith(('/', '.lock')): raise ValueError('Invalid branch')
    if not re.fullmatch(r'[0-9a-f]{40}',sha): raise ValueError('Expected full 40-character SHA')
    if url.lower()!=f'https://github.com/renesas/{name}'.lower(): raise ValueError('Unexpected repository URL')
    path='software-building-blocks/'+name
    entries=git('config','-f','.gitmodules','--get-regexp',r'^submodule\..*\.path$')
    keys=[line.split()[0][:-5] for line in entries.splitlines() if line.split(maxsplit=1)[-1]==path]
    if len(keys)!=1: raise ValueError('SBB is not registered in Xplore')
    if git('config','-f','.gitmodules','--get',keys[0]+'.url').rstrip('/').removesuffix('.git').lower()!=url.lower(): raise ValueError('Registered URL differs')
    if git('config','-f','.gitmodules','--get',keys[0]+'.branch',check=False)!=branch: raise ValueError('Release branch differs from registered tracking branch')
    old=git('rev-parse','HEAD:'+path)
    if not re.fullmatch(r'[0-9a-f]{40}',old): raise ValueError('Invalid existing gitlink')
    if old==sha: raise ValueError('Requested SHA already pinned in Xplore')
    with tempfile.TemporaryDirectory() as td:
        git('init','-q',td)
        git('-C',td,'-c','protocol.file.allow=never','fetch','-q','--no-tags',url+'.git','refs/heads/'+branch)
        git('-C',td,'cat-file','-e',sha+'^{commit}')
        if subprocess.run(['git','-C',td,'merge-base','--is-ancestor',sha,'FETCH_HEAD']).returncode: raise ValueError('Requested SHA is not reachable from release branch')
        # Do not silently roll back an approved Xplore revision.
        git('-C',td,'fetch','-q','--no-tags',url+'.git',old)
        if subprocess.run(['git','-C',td,'merge-base','--is-ancestor',old,sha]).returncode: raise ValueError('Requested SHA is not a descendant of pinned Xplore SHA; manual exceptional review required')
    Path(a.output).write_text(json.dumps({'name':name,'path':path,'url':url,'branch':branch,'sha':sha,'old':old,'description':req('Update Description')},indent=2)+'\n')
    print(f'[PASS] {path}: {old} -> {sha}')
if __name__=='__main__':
    try: main()
    except (ValueError,OSError,subprocess.TimeoutExpired) as e:
        print('::error::'+str(e));raise SystemExit(1)
