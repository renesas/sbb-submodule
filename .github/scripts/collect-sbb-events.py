#!/usr/bin/env python3
"""Collect GitHub Actions event artifacts; report missing records explicitly."""
import argparse, io, json, os, pathlib, re, urllib.request, urllib.error, zipfile
from datetime import datetime, timezone, timedelta
p=argparse.ArgumentParser()
p.add_argument('--repository',action='append',required=True)
p.add_argument('--output',required=True)
p.add_argument('--days',type=int,default=30)
a=p.parse_args()
root=pathlib.Path(a.output);root.mkdir(parents=True,exist_ok=True)
cutoff=datetime.now(timezone.utc)-timedelta(days=a.days)
counts={'artifacts_seen':0,'eligible':0,'downloaded':0,'new_events':0,'errors':0}
def api(url,token,artifact=False):
 headers={'Authorization':f'Bearer {token}','Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'xplore-workflow-reporting'}
 req=urllib.request.Request(url,headers=headers)
 if not artifact:
  with urllib.request.urlopen(req,timeout=60) as response:return response.read()
 # GitHub's archive endpoint returns a signed, short-lived redirect URL.
 # Do not forward GitHub Authorization to the redirected object-storage host.
 class NoRedirect(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,request,fp,code,msg,headers,newurl):return None
 opener=urllib.request.build_opener(NoRedirect)
 try:
  with opener.open(req,timeout=60) as response:return response.read()
 except urllib.error.HTTPError as exc:
  if exc.code not in (301,302,303,307,308):raise
  location=exc.headers.get('Location')
  if not location or not location.startswith('https://'):raise ValueError('Invalid artifact redirect URL')
  redirected=urllib.request.Request(location,headers={'User-Agent':'xplore-workflow-reporting'})
  with urllib.request.urlopen(redirected,timeout=60) as response:return response.read()
for repo in a.repository:
 token=os.getenv('PRIVATE_GH_TOKEN') if repo.endswith('/r365_upload_script') else os.getenv('GH_TOKEN')
 if not token:
  print(f'[SKIP] {repo}: missing access token');continue
 print(f'[REPOSITORY] {repo}')
 for page in range(1,11):
  try:
   result=json.loads(api(f'https://api.github.com/repos/{repo}/actions/artifacts?per_page=100&page={page}',token))
  except (urllib.error.URLError,ValueError) as exc:
   counts['errors']+=1;print(f'[ERROR] Cannot list artifacts: {repo}: {exc}');break
  items=result.get('artifacts',[])
  if not items:break
  counts['artifacts_seen']+=len(items)
  for item in items:
   name=item.get('name','')
   if name!='xplore-lifecycle-event' and not name.startswith('sbb-validation-'):continue
   if item.get('expired'):continue
   created=datetime.fromisoformat(item['created_at'].replace('Z','+00:00'))
   if created<cutoff:continue
   counts['eligible']+=1
   try:
    data=api(item['archive_download_url'],token,artifact=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
     for entry in archive.namelist():
      if not entry.endswith('.json'):continue
      event=json.loads(archive.read(entry))
      if not isinstance(event,dict) or 'stage' not in event:continue
      counts['downloaded']+=1
      event.setdefault('repository',repo)
      event_id=event.get('event_id') or f'{repo}:{item["id"]}:{entry}'
      filename=re.sub(r'[^A-Za-z0-9_-]','_',event_id)+'.json'
      path=root/filename
      if not path.exists():
       path.write_text(json.dumps(event,indent=2)+'\n')
       counts['new_events']+=1
   except (urllib.error.URLError,zipfile.BadZipFile,ValueError,KeyError) as exc:
    counts['errors']+=1;print(f'[ERROR] Artifact {item.get("id")} ({name}): {exc}')
  if len(items)<100:break
existing=len(list(root.glob('*.json')))
print('[SUMMARY] '+json.dumps({**counts,'total_event_files':existing}))
summary=os.getenv('GITHUB_STEP_SUMMARY')
if summary:
 with open(summary,'a') as out:
  out.write('## SBB event collection\n\n')
  for k,v in {**counts,'total_event_files':existing}.items():out.write(f'- {k}: **{v}**\n')
if existing==0:
 raise SystemExit('[ERROR] No lifecycle events collected. Check artifact listing and download errors above.')
