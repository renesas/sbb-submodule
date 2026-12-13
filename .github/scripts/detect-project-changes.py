#!/usr/bin/env python3
"""Preflight: select changed R365 projects for one pinned SBB submodule."""
import argparse, subprocess, pathlib, json, sys, xml.etree.ElementTree as ET

def git(*args, cwd=None, check=True):
    p=subprocess.run(['git',*args],cwd=cwd,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if check and p.returncode: raise RuntimeError(p.stderr.strip())
    return p.stdout.strip() if p.returncode==0 else ''

def pointer(sha,path):
    x=git('ls-tree',sha,'--',path)
    fields=x.split()
    return fields[2] if len(fields)>=4 and fields[0]=='160000' and fields[1]=='commit' else None

def projects(xmlbytes):
    root=ET.fromstring(xmlbytes)
    result=[]
    for board in root.findall('./descriptiveMetadata/anatomicalMetadata/supportedBoards/board'):
        d=board.findtext('projectDirectory')
        if d: result.append(d.strip())
    return sorted(set(result))

def main():
    a=argparse.ArgumentParser();a.add_argument('--sbb',required=True);a.add_argument('--before',required=True);a.add_argument('--after',required=True);a.add_argument('--output',required=True);args=a.parse_args()
    path=args.sbb
    old=pointer(args.before,path);new=pointer(args.after,path)
    if not new: raise RuntimeError(f'Not a submodule gitlink: {path}')
    if old==new:
        print(f'[SKIP] {path}: unchanged gitlink');pathlib.Path(args.output).write_text('');return
    # Clone only the selected public submodule to inspect metadata and changed projects.
    cfg=git('config','-f','.gitmodules','--get-regexp',r'^submodule\..*\.path$')
    key=next((line.split()[0] for line in cfg.splitlines() if line.split(maxsplit=1)[1]==path),None)
    if not key: raise RuntimeError(f'No .gitmodules entry for {path}')
    url=git('config','-f','.gitmodules','--get',key[:-5]+'.url')
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        git('clone','-q','--no-checkout',url,td)
        git('fetch','-q','origin',new,cwd=td)
        if old: git('fetch','-q','origin',old,cwd=td)
        metadata=git('show',f'{new}:metadata.r365.xml',cwd=td)
        if not metadata: raise RuntimeError(f'[FAIL] Missing metadata.r365.xml: {path}')
        names=projects(metadata.encode())
        if not names: raise RuntimeError(f'[FAIL] No projectDirectory entries in metadata.r365.xml: {path}')
        if not old:
            print(f'[CHANGED] {path}: new submodule, projects={names}')
            selected=names
        else:
            changed=git('diff','--name-only',old,new,cwd=td).splitlines()
            if not changed:
                selected=[]
            else:
                # Shared source, metadata or configuration changes can affect every project.
                shared=any(not f.lower().startswith('examples/vscode/') for f in changed)
                selected=names if shared else [n for n in names if any(f.lower().startswith(f'examples/vscode/{n}/'.lower()) for f in changed)]
            print(f'[STATUS] {path}: {len(changed)} changed files; {len(selected)} affected project(s): {selected}')
    pathlib.Path(args.output).write_text(json.dumps(selected))
    if not selected: print(f'[SKIP] {path}: no project changes; private uploader not dispatched')

if __name__=='__main__':
    try: main()
    except Exception as e: print(f'::error::{e}',file=sys.stderr);sys.exit(1)
