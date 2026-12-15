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
    print(f'[COMPARE] {path} before={args.before} old_gitlink={old or "missing"} after={args.after} new_gitlink={new or "missing"}')
    if not new:
        entry = git('ls-tree', args.after, '--', path)
        old_entry = git('ls-tree', args.before, '--', path)
        pathlib.Path(args.output).write_text('[]')
        if not entry:
            if old:
                print(f'[SKIP] {path}: removed submodule in after commit {args.after}; no R365 upload')
            elif not old_entry:
                print(f'[SKIP] {path}: no gitlink in either commit; no R365 upload')
            else:
                raise RuntimeError(f'[FAIL] {path}: before entry is not a valid gitlink: {old_entry}')
            return
        raise RuntimeError(f'[FAIL] {path}: expected mode 160000 commit in after {args.after}, found: {entry}')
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
                # Only metadata changes affect every declared project; unrelated files do not.
                shared=any(f.lower() == 'metadata.r365.xml' for f in changed)
                selected=names if shared else [n for n in names if any(f.lower().startswith(f'examples/vscode/{n}/'.lower()) for f in changed)]
            print(f'[STATUS] {path}: {len(changed)} changed files; {len(selected)} affected project(s): {selected}')
    pathlib.Path(args.output).write_text(json.dumps(selected))
    if not selected: print(f'[SKIP] {path}: no project changes; private uploader not dispatched')

if __name__=='__main__':
    try: main()
    except Exception as e: print(f'::error::{e}',file=sys.stderr);sys.exit(1)
