#!/usr/bin/env python3
"""Build Xplore SBB lifecycle dashboard with per-project R365 results."""
import argparse,collections,datetime,html,json,pathlib,urllib.parse
p=argparse.ArgumentParser()
p.add_argument('--events',default='report/events')
p.add_argument('--output',default='report/dashboard/index.html')
a=p.parse_args()
def esc(v):return html.escape(str(v if v is not None else ''),quote=True)
def time(e):
 s=e.get('timestamp') or ''
 try:return datetime.datetime.fromisoformat(s.replace('Z','+00:00')).strftime('%Y-%m-%d %H:%M UTC')
 except ValueError:return s
def cell(v, cls=''):
 return f'<td class="{cls}">{esc(v)}</td>' if cls else '<td>'+esc(v)+'</td>'
def status(e):
 v=str(e.get('status') or 'unknown').lower()
 cls=v if v in ('passed','failed','skipped','dry_run') else 'unknown'
 return f'<td><span class="pill {cls}">{esc(v)}</span></td>'
def link(e):
 u=e.get('workflow_url') or ''
 if not u.startswith('https://github.com/') or urllib.parse.urlsplit(u).hostname!='github.com':return '<td></td>'
 return f'<td><a href="{esc(u)}" rel="noopener noreferrer" target="_blank">Run</a></td>'
def table(headers,rows,environment_header=False):
 return '<div class="scroll"><table><thead><tr>'+''.join('<th class="environment-header">'+esc(h)+'</th>' if environment_header and h=='R365' else '<th>'+esc(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+r+'</tr>' for r in rows)+'</tbody></table></div>'
events=[];bad=0
for f in sorted(pathlib.Path(a.events).glob('*.json')):
 try:
  e=json.loads(f.read_text(encoding='utf-8-sig'))
  if isinstance(e,dict) and e.get('event_id'):events.append(e)
  else:bad+=1
 except (OSError,ValueError):bad+=1
# Multiple versions of the same event can be collected; keep latest timestamp.
unique={}
for e in events:
 key=e['event_id']
 if key not in unique or (e.get('timestamp') or '')>(unique[key].get('timestamp') or ''):unique[key]=e
events=sorted(unique.values(),key=lambda e:e.get('timestamp') or '',reverse=True)
# Display-only classification: never modify persisted event JSON or infer a replacement SHA.
known_parent_shas={str(e.get('xplore_sha')).lower() for e in events if e.get('xplore_sha')}
def legacy_reason(e):
 if e.get('stage')!='r365_upload':return ''
 if int(e.get('schema_version') or 0)>=3 and e.get('source_repository') and e.get('xplore_sha'):return ''
 if e.get('repository')!='renesas/r365_upload_script':return ''
 sha=str(e.get('commit_sha') or '').lower()
 if sha and sha in known_parent_shas:
  return 'Legacy: commit_sha matches a known parent SHA; original event retained'
 return 'Legacy: pre-correlation R365 event; SBB SHA not verified'
legacy={e['event_id']:legacy_reason(e) for e in events if legacy_reason(e)}
groups=collections.defaultdict(list)
for e in events:
 key=('legacy:'+e['event_id'] if e['event_id'] in legacy else e.get('correlation_id') or (f"{e.get('repository','unknown')}:run:{e.get('workflow_run_id','unknown')}"))
 groups[key].append(e)
summary=[]
for key,items in sorted(groups.items(),key=lambda x:max((e.get('timestamp') or '') for e in x[1]),reverse=True):
 latest=items[0]
 stages=', '.join(dict.fromkeys(str(e.get('stage') or 'unknown') for e in items))
 summary.append(cell(('Legacy: ' if latest['event_id'] in legacy else '')+(latest.get('sbb') or 'Unresolved'))+cell(latest.get('commit_sha') or 'Not captured')+cell(key)+status(latest)+cell(time(latest))+cell(stages))
project_events=[e for e in events if e.get('stage')=='r365_project_upload' or (e.get('project_directory') and e.get('status_scope')=='project_upload_step')]
project_rows=[]
for e in project_events:
 directory=e.get('project_directory') or ''
 project_rows.append(cell(directory.rsplit('/',1)[-1])+cell(directory)+status(e)+cell(e.get('environment') or 'N/A')+cell(e.get('sbb') or '')+cell(e.get('commit_sha') or '')+cell(time(e))+link(e))
history=[]
for e in events:
 history.append(cell(time(e))+cell(('Legacy: ' if e['event_id'] in legacy else '')+(e.get('sbb') or 'Unresolved'))+cell(e.get('commit_sha') or 'Not captured')+cell(e.get('stage') or 'unknown')+status(e)+cell(e.get('environment') or 'N/A', 'environment-cell')+cell(e.get('project_directory') or '')+cell(legacy.get(e['event_id'],'Current') if e.get('stage')=='r365_upload' else '')+link(e))
style='''body{font:15px system-ui,sans-serif;max-width:1600px;margin:24px auto;padding:0 16px;color:#192536}h1{margin-bottom:4px}.sub{color:#475569}input{padding:12px;border:1px solid #94a3b8;border-radius:6px;width:min(100%,520px);box-sizing:border-box}table{border-collapse:collapse;width:100%;margin:14px 0 28px}th,td{border-bottom:1px solid #dce3ea;padding:10px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#eaf1f8}tbody tr:nth-child(even){background:#f8fafc}.scroll{overflow:auto}.environment-cell,th.environment-header{min-width:90px;white-space:nowrap}.pill{display:inline-block;padding:4px 10px;border-radius:16px;background:#e2e8f0;white-space:nowrap;min-width:75px;text-align:center;box-sizing:border-box}td:has(.pill){min-width:100px;white-space:nowrap}.passed{background:#dcfce7;color:#14532d}.failed{background:#fee2e2;color:#7f1d1d}.skipped{background:#fef3c7;color:#78350f}.dry_run{background:#dbeafe;color:#1e40af}a{color:#075cb5}tr[hidden]{display:none}@media(prefers-color-scheme:dark){body{background:#121a24;color:#f1f5f9}.sub{color:#cbd5e1}th{background:#243448}tbody tr:nth-child(even){background:#1e293b}td,th{border-color:#475569}}'''
page='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Xplore SBB Workflow History</title><style>'+style+'</style><h1>Xplore SBB Workflow History</h1><p class="sub">Traceable workflow events. A successful upload job does not independently verify R365 portal availability or QA.</p><label>Filter SBB, SHA, project, stage or status<br><input id="filter" placeholder="Search history"></label>'
page+='<h2>Lifecycle overview</h2>'+table(['SBB','Commit SHA','Correlation','Latest result','Last update','Stages observed'],summary)
page+='<h2>R365 Project Results</h2>'
page+=table(['Project name','Project directory','Upload status','Environment','SBB','SBB commit SHA','Time (UTC)','Uploader workflow'],project_rows) if project_rows else '<p class="sub">No per-project R365 events recorded yet.</p>'
page+='<h2>Legacy R365 records</h2><p class="sub">Historical events are preserved unchanged. Legacy labels are display-only; the SBB SHA is not silently corrected.</p>'+table(['Time (UTC)','SBB','Recorded SHA','Reason','Original run'],[cell(time(e))+cell(e.get('sbb') or '')+cell(e.get('commit_sha') or '')+cell(legacy[e['event_id']])+link(e) for e in events if e['event_id'] in legacy])+'<h2>Event history</h2>'+table(['Time (UTC)','SBB','Commit SHA','Stage','Status','R365','Project directory','Record classification','Details'],history,environment_header=True)
page+='<script>document.getElementById("filter").addEventListener("input",function(){const q=this.value.trim().toLowerCase();document.querySelectorAll("tbody tr").forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(q))})</script></html>'
out=pathlib.Path(a.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(page,encoding='utf-8')
print(f'Built {out}: {len(events)} events, {len(project_events)} project results, {bad} invalid files')
