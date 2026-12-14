#!/usr/bin/env python3
"""Batched GitHub GraphQL branch-tip lookup; failures fall back to Git in caller."""
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

def git(*args):
    return subprocess.run(['git', *args], check=True, capture_output=True, text=True).stdout.strip()

def main():
    entries = []
    for line in git('config', '-f', '.gitmodules', '--get-regexp', r'^submodule\..*\.path$').splitlines():
        key, path = line.split(None, 1)
        section = key[:-5]
        url = git('config', '-f', '.gitmodules', '--get', section + '.url')
        branch = subprocess.run(['git','config','-f','.gitmodules','--get',section+'.branch'],capture_output=True,text=True).stdout.strip() or 'main'
        m = re.fullmatch(r'https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?', url, re.I) or re.fullmatch(r'git@github\.com:([^/]+)/([^/]+?)(?:\.git)?',url,re.I)
        entries.append({'path':path,'url':url,'branch':branch,'owner':m.group(1) if m else None,'repo':m.group(2) if m else None,'latest':None})
    token=os.environ.get('GH_TOKEN')
    eligible=[e for e in entries if token and e['owner'] and e['branch'] not in ('HEAD','.')]
    for offset in range(0,len(eligible),20):
        batch=eligible[offset:offset+20]
        decl=[]; fields=[]; variables={}
        for i,e in enumerate(batch):
            for field,value in [('owner',e['owner']),('repo',e['repo']),('ref','refs/heads/'+e['branch'])]:
                decl.append(f'${field}{i}:String!');variables[f'{field}{i}']=value
            fields.append(f'r{i}:repository(owner:$owner{i},name:$repo{i}){{ref(qualifiedName:$ref{i}){{target{{... on Commit{{oid}}}}}}}}')
        payload=json.dumps({'query':'query('+','.join(decl)+'){'+' '.join(fields)+'}','variables':variables}).encode()
        request=urllib.request.Request('https://api.github.com/graphql',payload,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json','User-Agent':'xplore-sbb-scanner'})
        try:
            with urllib.request.urlopen(request,timeout=30) as response: data=json.load(response)
            if data.get('errors'): raise ValueError(str(data['errors']))
            for i,e in enumerate(batch):
                e['latest']=(((data.get('data',{}).get(f'r{i}') or {}).get('ref') or {}).get('target') or {}).get('oid')
        except Exception as exc:
            print(f'::warning::GraphQL batch failed; Git fallback applies: {exc}',file=sys.stderr)
    Path(os.environ['GRAPHQL_REPORT']).write_text(json.dumps(entries,indent=2)+'\n')
    print(f'[GRAPHQL] total={len(entries)} resolved={sum(bool(e["latest"]) for e in entries)}')

if __name__=='__main__': main()
