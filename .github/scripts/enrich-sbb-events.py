#!/usr/bin/env python3
"""Enrich historical and new events using GitHub issue/PR facts, then correlate by pinned SHA.

Only evidence-backed fields are filled. No branch tip is substituted for a pinned gitlink SHA.
"""
import argparse,collections,json,os,pathlib,re,urllib.request,urllib.error
p=argparse.ArgumentParser();p.add_argument('--events',required=True);a=p.parse_args()
root=pathlib.Path(a.events);token=os.getenv('GH_TOKEN','');cache={}
def get(repo,endpoint):
 key=(repo,endpoint)
 if key in cache:return cache[key]
 if not token:return None
 req=urllib.request.Request(f'https://api.github.com/repos/{repo}/{endpoint}',headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'xplore-reporting'})
 try:
  with urllib.request.urlopen(req,timeout=20) as response:result=json.load(response)
 except (urllib.error.URLError,ValueError):result=None
 cache[key]=result;return result

def parse(text):
 text=text or ''
 path=re.search(r'software-building-blocks/[A-Za-z0-9_.-]+',text)
 # Match both Issue Form heading and PR bullet format.
 sha=re.search(r'(?im)^\s*(?:#{2,5}\s*|[-*]\s*)?(?:requested\s+sha|target\s+sha|commit\s+sha)\s*:\s*`?([a-f0-9]{40})',text)
 if not sha:
  sha=re.search(r'(?im)^\s*#{2,5}\s*(?:requested\s+sha|commit\s+sha)\s*\n\s*`?([a-f0-9]{40})',text)
 repo=re.search(r'https://github\.com/(renesas/[A-Za-z0-9_.-]+)',text)
 return {'sbb_path':path.group(0) if path else None,'commit_sha':sha.group(1).lower() if sha else None,'source_repository':repo.group(1) if repo else None}
files=[];events=[]
for file in root.glob('*.json'):
 try:
  obj=json.loads(file.read_text())
  if isinstance(obj,dict):files.append(file);events.append(obj)
 except (OSError,ValueError):pass
# Collect explicit issue/PR evidence, including linked issue number in PR description.
for e in events:
 repo=e.get('repository') or '';issue=e.get('issue_number');pr=e.get('pr_number')
 if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo):continue
 docs=[]
 if issue:
  doc=get(repo,f'issues/{issue}')
  if doc:docs.append(doc)
 if pr:
  doc=get(repo,f'pulls/{pr}')
  if doc:
   docs.append(doc)
   body=doc.get('body') or ''
   linked=re.search(r'(?i)\b(?:closes|fixes|resolves)\s+#(\d+)',body)
   if linked:
    e.setdefault('linked_issue_number',int(linked.group(1)))
    linked_doc=get(repo,f'issues/{linked.group(1)}')
    if linked_doc:docs.append(linked_doc)
   # Retrieve exact gitlink SHA from the PR's pinned head tree, not the parent commit.
   paths=[]
   for page in range(1,4):
    data=get(repo,f'pulls/{pr}/files?per_page=100&page={page}')
    if not isinstance(data,list):break
    paths += [f.get('filename') for f in data if re.fullmatch(r'software-building-blocks/[A-Za-z0-9_.-]+',f.get('filename',''))]
    if len(data)<100:break
   if len(set(paths))==1:
    path=paths[0];e['sbb_path']=e.get('sbb_path') or path
    head=(doc.get('head') or {}).get('sha')
    if head:
     # Git trees provide mode 160000 entries for submodules.
     commit=get(repo,f'git/commits/{head}')
     tree_sha=(commit or {}).get('tree',{}).get('sha')
     tree=get(repo,f'git/trees/{tree_sha}?recursive=1') if tree_sha else None
     entry=next((x for x in (tree or {}).get('tree',[]) if x.get('path')==path and x.get('mode')=='160000'),None)
     if entry:
      if e.get('commit_sha') and e['commit_sha']!=entry['sha']:e['sha_conflict']=True
      e['commit_sha']=entry['sha']
 for doc in docs:
  info=parse(doc.get('body'))
  for key,value in info.items():
   if value and not e.get(key):e[key]=value
  title=doc.get('title') or ''
  if not e.get('sbb_path'):
   match=re.search(r'software-building-blocks/[A-Za-z0-9_.-]+',title)
   if match:e['sbb_path']=match.group(0)
 if not e.get('sbb_path') and e.get('source_repository'):
  e['sbb_path']='software-building-blocks/'+e['source_repository'].split('/')[-1]
 if e.get('sbb_path'):e['sbb']=e['sbb_path'].split('/')[-1]
# Share facts only when an exact repository + issue/PR link or exact pinned SHA identifies the same change.
for e in events:
 if not e.get('stage') or e['stage']=='unknown':
  repo=e.get('repository') or ''
  name=e.get('workflow_name') or ''
  if not name and e.get('workflow_run_id'):
   run=get(repo,f'actions/runs/{e["workflow_run_id"]}')
   name=(run or {}).get('name') or ''
  if name:
   normalized=re.sub(r'[^a-z0-9]+','-',name.lower()).strip('-')
   aliases={'create-requested-sbb-update-pr':'process-sbb-update','validate-sbb-submission':'validate-sbb-submission','validate-xplore-sbb-submodules':'validate-xplore-submodules','request-upload-projects':'request-upload-projects','add-project-card':'add-project-card'}
   e['stage']=aliases.get(normalized,normalized)
for e in events:
 repo=e.get('repository') or '';sha=e.get('commit_sha');sbb=e.get('sbb')
 if sbb and sha and re.fullmatch(r'[a-fA-F0-9]{40}',str(sha)):
  e['correlation_id']=f'{repo}:sbb:{sbb}:sha:{sha.lower()}'
 elif e.get('linked_issue_number'):e['correlation_id']=f'{repo}:issue:{e["linked_issue_number"]}'
 elif e.get('issue_number'):e['correlation_id']=f'{repo}:issue:{e["issue_number"]}'
 elif e.get('pr_number'):e['correlation_id']=f'{repo}:pr:{e["pr_number"]}'
 else:e['correlation_id']=f'{repo}:run:{e.get("workflow_run_id") or e.get("event_id")}'
for file,e in zip(files,events):
 if json.loads(file.read_text())!=e:file.write_text(json.dumps(e,indent=2)+'\n')
print(f'[CORRELATE] processed={len(events)} resolved_sha={sum(bool(e.get("commit_sha")) for e in events)} resolved_sbb={sum(bool(e.get("sbb")) for e in events)} unresolved={sum(not e.get("sbb") for e in events)}')
