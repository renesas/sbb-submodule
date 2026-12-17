#!/usr/bin/env python3
"""Generate a readable SBB lifecycle view and searchable event history."""
import argparse,datetime,html,json,pathlib,collections
p=argparse.ArgumentParser();p.add_argument('--events',required=True);p.add_argument('--output',required=True);a=p.parse_args()
records=[]
for file in pathlib.Path(a.events).glob('*.json'):
 try:
  r=json.loads(file.read_text());
  if isinstance(r,dict) and r.get('stage'):records.append(r)
 except (OSError,ValueError):pass
records.sort(key=lambda r:r.get('timestamp') or '',reverse=True)
def esc(value):return html.escape(str(value or ''),quote=True)
def link(url,label):
 return f'<a href="{esc(url)}" rel="noopener noreferrer">{esc(label)}</a>' if str(url).startswith('https://github.com/') else esc(label)
def ts(s):
 try:return datetime.datetime.fromisoformat(s.replace('Z','+00:00')).strftime('%Y-%m-%d %H:%M UTC')
 except (ValueError,AttributeError):return str(s or '')
def status(s):return '<span class="pill '+esc(s)+'">'+esc(s or 'unknown')+'</span>'
def entity(r):return r.get('sbb') or (r.get('sbb_path') or '').split('/')[-1] or r.get('source_repository') or 'Unresolved'
def correlation(r):return r.get('correlation_id') or (r.get('repository','')+':'+entity(r)+':'+(r.get('commit_sha') or 'unresolved'))
groups=collections.defaultdict(list)
for r in records:groups[correlation(r)].append(r)
summary=[]
for key,group in sorted(groups.items(),key=lambda item:item[1][0].get('timestamp',''),reverse=True):
 latest=group[0];stages=', '.join(dict.fromkeys(r.get('stage','') for r in group));summary.append(f'<tr><td>{esc(entity(latest))}</td><td><code>{esc(latest.get("commit_sha") or "Not captured")}</code></td><td>{esc(key)}</td><td>{status(latest.get("status"))}</td><td>{esc(ts(latest.get("timestamp")))}</td><td>{esc(stages)}</td></tr>')
rows=[]
for r in records[:5000]:
 repo=r.get('repository','');issue=r.get('issue_number');pr=r.get('pr_number');refs=[]
 if issue:refs.append(link(f'https://github.com/{repo}/issues/{issue}',f'Issue #{issue}'))
 if pr:refs.append(link(f'https://github.com/{repo}/pull/{pr}',f'PR #{pr}'))
 if r.get('workflow_url'):refs.append(link(r['workflow_url'],'Run'))
 rows.append(f'<tr><td>{esc(ts(r.get("timestamp")))}</td><td>{esc(entity(r))}</td><td><code>{esc(r.get("commit_sha") or "Not captured")}</code></td><td>{esc(r.get("stage"))}</td><td>{status(r.get("status"))}</td><td>{esc(r.get("environment") or "N/A")}</td><td>{" · ".join(refs)}</td></tr>')
style='''<style>body{font:15px system-ui,sans-serif;max-width:1500px;margin:24px auto;padding:0 16px;color:#192536;background:#fff}h1{margin-bottom:4px}.sub{color:#475569}input{padding:12px;border:1px solid #94a3b8;border-radius:6px;width:min(100%,520px);box-sizing:border-box}table{border-collapse:collapse;width:100%;margin:14px 0 28px}th,td{border-bottom:1px solid #dce3ea;padding:10px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#eaf1f8}tbody tr:nth-child(even){background:#f8fafc}.scroll{overflow:auto}code{font-size:12px;overflow-wrap:anywhere}.pill{display:inline-block;padding:3px 9px;border-radius:16px;background:#e2e8f0}.passed{background:#dcfce7;color:#14532d}.failed{background:#fee2e2;color:#7f1d1d}.skipped{background:#fef3c7;color:#78350f}a{color:#075cb5}button{padding:9px;border:1px solid #64748b;border-radius:4px;cursor:pointer}@media(prefers-color-scheme:dark){body{background:#121a24;color:#f1f5f9}.sub{color:#cbd5e1}th{background:#243448}tbody tr:nth-child(even){background:#1e293b}td,th{border-color:#475569}}</style>'''
page='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Xplore SBB Workflow History</title>'+style+'<h1>Xplore SBB Workflow History</h1><p class="sub">Traceable workflow events. A passed upload request does not prove R365 publication or QA.</p><label>Filter SBB, SHA, issue, PR, stage or status<br><input id="filter" placeholder="Search history"></label><h2>Lifecycle overview</h2><div class="scroll"><table><thead><tr><th>SBB</th><th>Commit SHA</th><th>Correlation</th><th>Latest result</th><th>Last update</th><th>Stages observed</th></tr></thead><tbody>'+''.join(summary)+'</tbody></table></div><h2>Event history</h2><div class="scroll"><table><thead><tr><th>Time (UTC)</th><th>SBB</th><th>Commit SHA</th><th>Stage</th><th>Status</th><th>R365</th><th>Details</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'
if not records:page+='<p role="status">No workflow events collected yet. Run the event collector and check its artifact download summary.</p>'
page+='''<script>const input=document.getElementById('filter');input.addEventListener('input',()=>{let q=input.value.trim().toLowerCase();document.querySelectorAll('tbody tr').forEach(row=>{row.hidden=!row.textContent.toLowerCase().includes(q)})})</script></html>'''
out=pathlib.Path(a.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(page);print(f'[DASHBOARD] {len(records)} events, {len(groups)} groups')
