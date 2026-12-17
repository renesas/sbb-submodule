#!/usr/bin/env python3
"""Collect GitHub Actions JSON artifacts into append-only local event files."""
import argparse, io, json, os, pathlib, re, urllib.request, urllib.error, zipfile
P=argparse.ArgumentParser(); P.add_argument('--repository',action='append',required=True);P.add_argument('--output',required=True);P.add_argument('--days',type=int,default=30); A=P.parse_args()
from datetime import datetime,timezone,timedelta
cutoff=datetime.now(timezone.utc)-timedelta(days=A.days)
root=pathlib.Path(A.output);root.mkdir(parents=True,exist_ok=True)
def api(url,token):
 req=urllib.request.Request(url,headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'})
 with urllib.request.urlopen(req,timeout=40) as response:return response.read()
for repo in A.repository:
 token=os.environ.get('PRIVATE_GH_TOKEN') if repo.endswith('/r365_upload_script') else os.environ.get('GH_TOKEN')
 if not token:
  print('Skipping inaccessible repository',repo);continue
 for page in range(1,6):
  url=f'https://api.github.com/repos/{repo}/actions/artifacts?per_page=100&page={page}'
  try: artifacts=json.loads(api(url,token)).get('artifacts',[])
  except urllib.error.HTTPError as exc:
   print('Cannot read',repo,exc.code);break
  if not artifacts:break
  for item in artifacts:
   if item.get('name') not in ('xplore-lifecycle-event','sbb-validation-single') and not item.get('name','').startswith('sbb-validation-'):continue
   created=datetime.fromisoformat(item['created_at'].replace('Z','+00:00'))
   if created<cutoff or item.get('expired'):continue
   try:
    data=api(item['archive_download_url'],token)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
     for entry in z.namelist():
      if not entry.endswith('.json'):continue
      obj=json.loads(z.read(entry)); obj.setdefault('repository',repo)
      obj.setdefault('workflow_run_id',item.get('workflow_run',{}).get('id'))
      event_id=obj.get('event_id') or f"{repo}:{item['id']}:{entry}"
      filename=re.sub('[^A-Za-z0-9_-]','_',event_id)+'.json'
      path=root/filename
      if not path.exists():path.write_text(json.dumps(obj,indent=2)+'\n')
   except (ValueError,KeyError,urllib.error.HTTPError,zipfile.BadZipFile) as exc:print('Artifact error',item['id'],exc)
